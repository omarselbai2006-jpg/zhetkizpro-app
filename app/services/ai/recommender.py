"""Рекомендации по заказам: шаблоны на основе ML и необязательный LLM-ассистент."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime

import anthropic

from app import config, utils
from app.context import AppContext
from app.models import Order
from app.services.ai.predictor import OrderInput, Prediction, get_predictor, risk_level
from app.services.decision.service import DecisionService

logger = logging.getLogger(__name__)
SOURCE_ML = "ML моделі"
SOURCE_LLM = "LLM ассистент"
HIGH_LOAD = 8
LONG_DISTANCE_KM = 600
SYSTEM_PROMPT = (
    "Сен Қазақстандағы жеткізу қызметінің диспетчеріне көмектесетін талдаушысың. "
    "Тек берілген құрылымды деректерге сүйен, дерек ойдан қоспа. "
    "Қазақ тілінде 3–5 нақты ұсыныс бер, әрқайсысы бір сөйлем. "
    "Соңында бір сөйлеммен болжамның шектеуін атап өт."
)


class LlmUnavailableError(Exception):
    """LLM недоступен: нет ключа, сети или получен отказ."""


@dataclass(frozen=True)
class Advice:
    """Рекомендации с указанием источника."""

    lines: list[str]
    source: str
    note: str = ""


@dataclass(frozen=True)
class ScoredOrder:
    """Активный заказ с оценкой ИИ."""

    order: Order
    hours: float
    probability: float
    level: str


def score_active_orders(ctx: AppContext) -> list[ScoredOrder]:
    """Оценить риск всех активных заказов, самые рискованные — первыми."""
    predictor = get_predictor()
    orders = ctx.orders.active()
    if not predictor.available or not orders:
        return []
    couriers = {c.id: c for c in ctx.couriers.search()}
    inputs = [
        OrderInput.from_courier(
            ctx,
            o.city_from,
            o.city_to,
            o.weight_kg,
            couriers.get(o.courier_id),
            datetime.strptime(o.created_at, utils.DATETIME_FORMAT),
        )
        for o in orders
    ]
    probabilities = predictor.late_probabilities(inputs)
    hours = predictor.predict_hours(inputs)
    scored = [
        ScoredOrder(o, float(h), float(p), risk_level(float(p)))
        for o, h, p in zip(orders, hours, probabilities, strict=True)
    ]
    scored.sort(key=lambda s: s.probability, reverse=True)
    return scored


def predict_order(ctx: AppContext, order: Order) -> Prediction:
    """Подробный прогноз по заказу с записью в журнал ИИ."""
    moment = datetime.strptime(order.created_at, utils.DATETIME_FORMAT)
    data = OrderInput.from_ids(ctx, order.city_from, order.city_to, order.weight_kg, order.courier_id, moment)
    result = get_predictor().predict(data)
    ctx.ai_log.add(order.id, data.__dict__, result.hours, result.late_probability, result.risk_level, result.confidence)
    return result


def template_lines(ctx: AppContext, order: Order, result: Prediction) -> list[str]:
    """Правила поверх прогноза ML; результат TOPSIS предлагает замену курьера."""
    if result.risk_level == config.RISK_LOW:
        return ["Кешігу қаупі төмен: қосымша шара қажет емес, тапсырысты жоспар бойынша жалғастырыңыз."]
    lines: list[str] = []
    best = DecisionService(ctx).best_courier(order.city_from, order.city_to, order.weight_kg)
    if best and best.courier_id != order.courier_id:
        lines.append(
            f"Курьерді ауыстырыңыз: TOPSIS бойынша ең қолайлысы — {best.name} (C* = {utils.fmt_score(best.score)})."
        )
    distance = ctx.cities.distance(order.city_from, order.city_to)
    if distance >= LONG_DISTANCE_KM:
        lines.append("Маршрутты өзгертіңіз: ұзақ бағыт үшін жедел тарифті немесе хаб арқылы нұсқаны тексеріңіз.")
    if order.courier_id and ctx.couriers.active_order_count(order.courier_id) >= HIGH_LOAD:
        lines.append("Курьер жүктемесі жоғары: тапсырыстардың бір бөлігін басқа курьерге беріңіз.")
    lines.append(
        f"Клиентке ескертіңіз: жоспарлы күн {utils.fmt_date(order.planned_date)}, "
        f"болжамды жеткізу уақыты ~{result.hours:.0f} сағ."
    )
    return lines


def llm_summary(ctx: AppContext, order: Order, result: Prediction) -> dict:
    """Структурированная сводка для LLM: только данные заказа и прогноза."""
    best = DecisionService(ctx).best_courier(order.city_from, order.city_to, order.weight_kg)
    return {
        "тапсырыс": {
            "код": order.code,
            "бағыт": f"{order.city_from_name} → {order.city_to_name}",
            "салмақ_кг": order.weight_kg,
            "курьер": order.courier_name,
            "мәртебе": order.status,
            "жоспарлы_күн": order.planned_date,
        },
        "болжам": {
            "сағат": round(result.hours, 1),
            "кешігу_ықтималдығы": round(result.late_probability, 3),
            "деңгей": result.risk_level,
            "сенімділік": round(result.confidence, 3),
        },
        "факторлар": [{"атауы": f.label, "мәні": f.value, "әсері_пп": round(f.effect, 1)} for f in result.factors],
        "шектеулер": result.warnings,
        "topsis_үздік_курьер": {"аты": best.name, "C": round(best.score, 3)} if best else None,
    }


def has_api_key() -> bool:
    """Задан ли ключ API."""
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def ask_llm(summary: dict) -> list[str]:
    """Запросить развёрнутую рекомендацию; ошибки превращаются в LlmUnavailableError."""
    if not has_api_key():
        raise LlmUnavailableError("API кілті орнатылмаған")
    client = anthropic.Anthropic(timeout=config.LLM_TIMEOUT_S, max_retries=config.LLM_MAX_RETRIES)
    model = os.environ.get("ANTHROPIC_MODEL", config.LLM_DEFAULT_MODEL)
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=config.LLM_MAX_TOKENS,
            betas=[config.LLM_FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": config.LLM_EFFORT},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": json.dumps(summary, ensure_ascii=False)}],
        )
    except anthropic.AuthenticationError as error:
        raise LlmUnavailableError("API кілті жарамсыз") from error
    except anthropic.RateLimitError as error:
        raise LlmUnavailableError("Сұраныс шегі асып кетті") from error
    except anthropic.APIConnectionError as error:
        raise LlmUnavailableError("Интернет байланысы жоқ") from error
    except anthropic.APIStatusError as error:
        logger.warning("LLM ошибка %s: %s", error.status_code, error.message)
        raise LlmUnavailableError("LLM қызметі жауап бермеді") from error
    if response.stop_reason == "refusal":
        raise LlmUnavailableError("LLM сұранысты орындаудан бас тартты")
    text = "\n".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise LlmUnavailableError("LLM бос жауап қайтарды")
    return [line.strip() for line in text.splitlines() if line.strip()]


def get_advice(ctx: AppContext, order: Order, result: Prediction) -> Advice:
    """Получить рекомендации: LLM при наличии ключа, иначе шаблон ML."""
    template = template_lines(ctx, order, result)
    if not has_api_key():
        return Advice(template, SOURCE_ML)
    try:
        return Advice(ask_llm(llm_summary(ctx, order, result)), SOURCE_LLM)
    except LlmUnavailableError as error:
        logger.info("Использован шаблон вместо LLM: %s", error)
        return Advice(template, SOURCE_ML, f"LLM қолжетімсіз: {error}")
