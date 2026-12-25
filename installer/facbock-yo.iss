; Inno Setup script for facbock.yo (FB → YouTube Uploader Pro).
; Compile on Windows after building the bundle (build_windows.bat):
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=4.49.59 installer\facbock-yo.iss
; or let the GitHub release workflow do it (.github/workflows/release.yml).
; The version is passed in with /DAppVersion; the default below must stay
; in sync with version.py (tests/test_packaging.py enforces this).

#ifndef AppVersion
  #define AppVersion "4.49.59"
#endif
#define AppName "facbock.yo — FB to YouTube Uploader Pro"
#define AppPublisher "eldjazaireldjadida4-web"
#define AppURL "https://github.com/eldjazaireldjadida4-web/facbock.yo"

[Setup]
AppId={{766EA5C5-5C0E-4914-8A29-1EDF344953CB}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
; Per-user install on purpose: the app keeps config, tokens, receipts and
; logs beside the program (APP_DIRECTORY), so the install directory MUST
; be writable by the user. Never install into Program Files.
DefaultDirName={localappdata}\Programs\facbock.yo
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\installer-output
OutputBaseFilename=facbock-yo-{#AppVersion}-windows-x86_64-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
UninstallDisplayName={#AppName}
; The uninstaller only removes files it installed; config.ini, tokens,
; receipts and logs created by the app at runtime stay in place, so a
; reinstall keeps the user's settings (delete the folder by hand for a
; full wipe).

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; The whole PyInstaller one-dir bundle (built by build_windows.bat).
; NEVER list a real config.ini, *_token.json or client_secrets.json here:
; user secrets must never ship inside the installer.
Source: "..\dist\facbock-yo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; First-run config from the shipped examples, only when the user has none
; yet (keeps settings across upgrades; never overwritten by reinstalls).
Source: "..\dist\facbock-yo\config.ini.example"; DestDir: "{app}"; DestName: "config.ini"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\dist\facbock-yo\rights_manifest.example.json"; DestDir: "{app}"; DestName: "rights_manifest.json"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\facbock-yo.exe"
Name: "{autoprograms}\facbock.yo Doctor (readiness check)"; Filename: "{app}\facbock-yo-doctor.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\facbock-yo.exe"; Tasks: desktopicon

[Registry]
; Remove the bridge autostart Run value on uninstall (created by the app).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "facbock-yo-bridge"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\facbock-yo.exe"; Description: "Launch facbock.yo"; Flags: postinstall nowait skipifsilent unchecked

[UninstallRun]
; Remove the logon scheduled task created by enable_auto_start.ps1, so
; uninstalling does not leave Windows trying to start a deleted program
; at every sign-in. schtasks returns a nonzero exit code when the task
; does not exist (auto-start was never enabled); Inno Setup does not
; fail or abort the uninstall on a nonzero [UninstallRun] exit code, so
; this cleanup is best-effort and safe when the task is absent.
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""FB-YouTube-Uploader"" /F"; Flags: runhidden

[Code]
{ After an upgrade the installer closes the running bridge to replace
  the exe; relaunch it when autostart+enabled are set in config.ini so
  the bridge does not stay dead until next login.

  The config is parsed section-aware, line by line, instead of searching
  for one exact spelling: 'enabled=true', 'ENABLED = True', tabs around
  the '=' and the other configparser truthy values (1/yes/on) must all
  count, and an 'enabled' key in some other section must not. }
function IniValueIsTrue(Value: string): Boolean;
var
  CommentPos: Integer;
begin
  { Drop a trailing inline comment, then compare case-insensitively. }
  CommentPos := Pos(';', Value);
  if CommentPos > 0 then
    Value := Copy(Value, 1, CommentPos - 1);
  CommentPos := Pos('#', Value);
  if CommentPos > 0 then
    Value := Copy(Value, 1, CommentPos - 1);
  Value := Lowercase(Trim(Value));
  Result := (Value = 'true') or (Value = '1') or
            (Value = 'yes') or (Value = 'on');
end;

function BridgeFlagEnabled(Lines: TStringList; KeyName: string): Boolean;
var
  I: Integer;
  Line: string;
  Section: string;
  Key: string;
  Value: string;
  DelimPos: Integer;
  ColonPos: Integer;
  ClosePos: Integer;
  InBridgeSection: Boolean;
begin
  Result := False;
  InBridgeSection := False;
  for I := 0 to Lines.Count - 1 do
  begin
    Line := Trim(Lines[I]);
    if Line = '' then
    begin
      { Blank line: nothing to parse. }
    end
    else if (Line[1] = ';') or (Line[1] = '#') then
    begin
      { Comment line: ignore, even if it mentions enabled=true. }
    end
    else if Line[1] = '[' then
    begin
      ClosePos := Pos(']', Line);
      if ClosePos > 2 then
        Section := Lowercase(Trim(Copy(Line, 2, ClosePos - 2)))
      else
        Section := '';
      InBridgeSection := Section = 'bridge';
    end
    else if InBridgeSection then
    begin
      { configparser accepts '=' or ':'; spaces/tabs around either are
        optional, so split on the delimiter and trim both sides. }
      DelimPos := Pos('=', Line);
      ColonPos := Pos(':', Line);
      if (ColonPos > 0) and ((DelimPos = 0) or (ColonPos < DelimPos)) then
        DelimPos := ColonPos;
      if DelimPos > 1 then
      begin
        Key := Lowercase(Trim(Copy(Line, 1, DelimPos - 1)));
        Value := Copy(Line, DelimPos + 1, Length(Line) - DelimPos);
        if Key = KeyName then
          Result := IniValueIsTrue(Value);
      end;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigPath: string;
  Lines: TStringList;
  ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    ConfigPath := ExpandConstant('{app}\config.ini');
    if FileExists(ConfigPath) then
    begin
      Lines := TStringList.Create;
      try
        Lines.LoadFromFile(ConfigPath);
        if BridgeFlagEnabled(Lines, 'enabled') and
           BridgeFlagEnabled(Lines, 'autostart') then
          Exec(ExpandConstant('{app}\facbock-yo.exe'), '--bridge-autostart-run',
               ExpandConstant('{app}'), SW_HIDE, ewNoWait, ResultCode);
      finally
        Lines.Free;
      end;
    end;
  end;
end;
