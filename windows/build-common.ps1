# Shared compiler inputs for runtime, regression, and setup-source builds.
# Dot-sourcing declares paths only; it must not compile, install, or start anything.
$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$framework = Split-Path $compiler
$kjWindowsSource = Join-Path $PSScriptRoot 'src'
$kjSharedSource = Join-Path (Split-Path $PSScriptRoot -Parent) 'shared/engine'
# Exactly the files also compiled by the macOS engine project.
$kjSharedSourceNames = @(
    'Core', 'IndexedStore', 'Configuration', 'ControlItalics', 'CopiedConversion',
    'Hindi', 'IndicScripts', 'Itrans', 'Number', 'Vocabulary', 'SingleLetters',
    'SelectionFormatting'
)
function Get-KjProductionSource([string]$Name) {
    $directory = if ($Name -in $kjSharedSourceNames) { $kjSharedSource } else { $kjWindowsSource }
    Join-Path $directory ($Name + '.cs')
}

# Conversion/configuration code has no dependency on the resident entry point.
$coreNames = @(
    'Core'
    'IndexedStore'
    'Vocabulary'
    'Hindi'
    'CopiedConversion'
    'IndicScripts'
    'Itrans'
    'Configuration'
    'ShortcutSettings'
    'Number'
    'SingleLetters'
    'ResidentReplacement'
    'SelectionFormatting'
    'ControlItalics'
)
$core = $coreNames | ForEach-Object { Get-KjProductionSource $_ }

# Preserve the relative ordering of partial Core declarations. Editor adapters and
# orchestration are separate source files, but still compile into one resident.
$runtimeNames = @(
    'LaunchRequests'
    'TriggerEditorStore'
    'TriggerEditorWindow'
    'WordShortcutInspector'
    'WordShortcutWindow'
    'TrayMenu'
    'TrayAppearance'
    'WindowAppearance'
    'CheatSheet'
    'ShortcutWindow'
    'AssemblyInfo'
    'SelectionCommit'
    'Native'
    'InDesignSelection'
    'InDesignFindSyntax'
    'InDesignFindField'
    'ExcelCellField'
    'WordApplication'
    'WordSearchField'
    'WordCommentFocus'
    'WordFocusMonitor'
    'ClipboardSnapshot'
    'InputHookThread'
    'WordNativeTiming'
    'WordSelection'
    'WordNotes'
    'SafeEdit'
    'Runtime'
    'ResidentInput'
    'Program'
)
$runtime = $core + ($runtimeNames | ForEach-Object { Get-KjProductionSource $_ })
$references = @(
    '/r:System.Windows.Forms.dll'
    '/r:System.Drawing.dll'
    ('/r:' + (Join-Path $framework 'WPF/UIAutomationClient.dll'))
    ('/r:' + (Join-Path $framework 'WPF/UIAutomationTypes.dll'))
    ('/r:' + (Join-Path $framework 'WPF/WindowsBase.dll'))
)

# Setup and its rollback integration test compile the same implementation.
# The test uses a library target and never calls the installer entry point.
$setupSourceNames = @(
    'AssemblyInfo', 'Core', 'IndexedStore', 'Vocabulary', 'Hindi', 'Itrans',
    'CopiedConversion', 'IndicScripts', 'Configuration', 'SingleLetters',
    'Number', 'ResidentReplacement', 'SelectionFormatting', 'Setup',
    'SetupWindow', 'EspansoMigration', 'InstallTransaction', 'DistributionFiles',
    'ApplicationShortcuts'
)
$setupSources = $setupSourceNames | ForEach-Object { Get-KjProductionSource $_ }
