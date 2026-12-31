; 声坊安装包 —— 用 Inno Setup 6 编译本文件（https://jrsoftware.org/isdl.php）
;
; 编译前先把发布文件夹拼好：build_exe.py 生成 Shengfang.exe，
; 再生成 release\Shengfang（agent 的 make_release，或手动按 RELEASE_FILES 拷）。
; 编译：ISCC.exe installer.iss
;
; 这里故意用通配符整个目录带走，不逐个列文件。
; 之前逐个列的版本在引擎增删之后就烂掉了——还在引用 sfx_worker.py、
; bench_sfx.py 这些早已删除的文件，同时漏掉了后来新增的 audio_post.py、
; i18n.js 和三份说明。清单放在一个地方维护就够了。
; 装到用户目录下，不需要管理员权限。

#define AppName "声坊"
#define AppNameEn "Shengfang"
#define AppVersion "0.3.3"
#define AppExe "Shengfang.exe"
#define SrcDir "release\Shengfang"

[Setup]
AppId={{9F2C7A64-3B11-4E8D-9A2E-5C1D0B7E4A33}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppNameEn}
DefaultDirName={localappdata}\Programs\{#AppNameEn}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename={#AppNameEn}-Setup-{#AppVersion}
SetupIconFile=assets\shengfang.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 模型和虚拟环境是装好之后才下载的，装机包本身只有十几 MB
DirExistsWarning=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"

[Files]
; 整个发布文件夹原样带走，内容由 make_release 决定
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}";        Filename: "{app}\{#AppExe}"; IconFilename: "{app}\assets\shengfang.ico"
Name: "{group}\卸载 {#AppName}";    Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}";  Filename: "{app}\{#AppExe}"; IconFilename: "{app}\assets\shengfang.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "立即启动 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 这些是运行时才产生的，装机包里没有，卸载时要一并清掉。
; 加起来可能有二十几 GB，不清的话卸载完还留一地。
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\.venv-qwen"
Type: filesandordirs; Name: "{app}\.venv-chatterbox"
Type: filesandordirs; Name: "{app}\.venv-align"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\irodori"
Type: filesandordirs; Name: "{app}\cosyvoice"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\build"
Type: filesandordirs; Name: "{app}\dist"
Type: files;          Name: "{app}\.worker_token"
Type: files;          Name: "{app}\app_log.txt"
Type: files;          Name: "{app}\launcher_log.txt"

[Messages]
; 卸载时提醒一句：outputs 和克隆的音色是用户自己的东西，不动
ConfirmUninstall=确定要卸载 %1 吗？你生成的音频（outputs）和克隆的音色会保留下来。
