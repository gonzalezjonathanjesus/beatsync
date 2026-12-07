; Instalador de BeatSync (Inno Setup 6). Lo compila crear_instalador.bat.
#define AppName "BeatSync"
#define AppVersion "4.2.0-beta.10"
#define AppPublisher "The Surreal Records"
#define AppExe "BeatSync.exe"

[Setup]
AppId={{6F3B2C1E-8A4D-4E5B-9C7A-2D1F0B3E4A55}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion=4.2.0.10
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
; Instalación por usuario (como VS Code o Spotify): no pide permisos de administrador
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=BeatSync-Setup-{#AppVersion}
SetupIconFile=..\app\assets\beatsync.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/ultra64
SolidCompression=yes
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ShowLanguageDialog=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\BeatSync\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir BeatSync"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; al desinstalar se saca también el script de Ableton (los ajustes en %APPDATA%\BeatSync quedan)
Type: filesandordirs; Name: "{userdocs}\Ableton\User Library\Remote Scripts\BeatSync"
Type: filesandordirs; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if DirExists(ExpandConstant('{userappdata}\BeatSync')) then
      if SuppressibleMsgBox('¿Borrar también tus ajustes de BeatSync (carpetas recientes, preferencias)?' + #13#10#13#10 +
                            'Tus beats y tus proyectos de Ableton no se tocan.', mbConfirmation, MB_YESNO, IDNO) = IDYES then
        DelTree(ExpandConstant('{userappdata}\BeatSync'), True, True, True);
end;
