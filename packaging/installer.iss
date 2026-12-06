; Установщик ЖеткізПро (Inno Setup 6).
; Сборка: ISCC.exe packaging\installer.iss  → website\downloads\ZhetkizPro-Setup-1.0.exe
; Права администратора не нужны: программа ставится в профиль пользователя.

#define AppName "ЖеткізПро"
#define AppVersion "1.0"
#define AppExe "ZhetkizPro.exe"

[Setup]
AppId={{6B1F2E4C-7A1D-4C8E-9F2B-3D5A7E9C1B20}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=ZhetkizPro
DefaultDirName={localappdata}\Programs\ZhetkizPro
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\website\downloads
OutputBaseFilename=ZhetkizPro-Setup-{#AppVersion}
SetupIconFile=zhetkizpro.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать значок на рабочем столе"; GroupDescription: "Дополнительно:"

[Files]
Source: "dist\ZhetkizPro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Удалить {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Запустить {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; База, модели и журнал, созданные программой при первом запуске
Type: filesandordirs; Name: "{localappdata}\ZhetkizPro"
