# Actual private owner-kit setup and current installed CORE consumption.
# The caller supplies a safely extracted, verified kit from its retained ZIP.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$QualificationRoot,
  [Parameter(Mandatory=$true)][string]$QualificationCommit,
  [Parameter(Mandatory=$true)][string]$CoreWork,
  [Parameter(Mandatory=$true)][string]$CoreEvidence,
  [Parameter(Mandatory=$true)][string]$Kit,
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Evidence,
  [ValidateSet('Prepare','Run')][string]$Stage = 'Prepare'
)
$ErrorActionPreference = 'Stop'
$ApplicationCheckout = (Resolve-Path -LiteralPath $ApplicationCheckout).Path
$QualificationRoot = (Resolve-Path -LiteralPath $QualificationRoot).Path
$CoreWork = (Resolve-Path -LiteralPath $CoreWork).Path
$CoreEvidence = (Resolve-Path -LiteralPath $CoreEvidence).Path
$Kit = (Resolve-Path -LiteralPath $Kit).Path
$Work = [System.IO.Path]::GetFullPath($Work)
$Evidence = [System.IO.Path]::GetFullPath($Evidence)
$setup = Join-Path $Kit 'tools/setup_musicgen.py'
$kitPython = Join-Path $Kit 'runtime/python.exe'
$bundle = Join-Path $CoreWork 'prepared'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$installation = Join-Path $Work 'musicgen-installed'
$moved = Join-Path $Work 'musicgen-moved'
$library = Join-Path $Work 'saved-library'
$audio = Join-Path $Work 'ffmpeg-full'
$ffmpeg = Join-Path $audio 'runtime/ffmpeg.exe'
$consumer = Join-Path $QualificationRoot 'carr-library/scripts/qualify_musicgen_owner_kit.py'
$prepareCore = Join-Path $QualificationRoot 'carr-library/scripts/prepare_owner_engine_core.ps1'
$coreState = Get-Content -LiteralPath (Join-Path $CoreEvidence 'core-state.json') -Raw | ConvertFrom-Json
if ($coreState.status -ne 'READY' -or $coreState.application_commit -ne '52d8e377992ac68c86cf598cdc3f69d15e66c726' -or [System.IO.Path]::GetFullPath($coreState.bundle) -cne [System.IO.Path]::GetFullPath($bundle)) { throw 'The current CORE preparation is not ready.' }
$checkTools = @'
import pathlib, shutil, subprocess, sys
root, kit = (pathlib.Path(value).resolve(strict=True) for value in sys.argv[1:3])
commit = sys.argv[3]
git = pathlib.Path(shutil.which('git')).resolve(strict=True)
def checked(*args):
    return subprocess.check_output([str(git), '--no-replace-objects', '-C', str(root), *args], timeout=15)
assert checked('rev-parse', 'HEAD').decode().strip() == commit
checked('diff', '--exit-code', 'HEAD', '--')
for name in ('scripts/qualify_musicgen_owner_kit.py', 'scripts/prepare_owner_engine_core.ps1',
             'scripts/qualify_musicgen_owner_kit.ps1', 'packaging/setup_musicgen.py'):
    path = root / 'carr-library' / name
    assert path.read_bytes() == checked('show', commit + ':carr-library/' + name), name
assert (kit / 'tools/setup_musicgen.py').read_bytes() == (root / 'carr-library/packaging/setup_musicgen.py').read_bytes()
print('PASS: exact qualification scripts and extracted owner setup bytes')
'@
$checkTools | & python -I -B -X utf8 - $QualificationRoot $Kit $QualificationCommit
if ($LASTEXITCODE -ne 0) { throw 'The qualification scripts or extracted setup helper changed.' }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$env:CARR_PROGRAM_DIR = $bundle
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
Remove-Item Env:FFREPORT -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $Evidence | Out-Null
if ($Stage -eq 'Prepare') {
  if (Test-Path -LiteralPath $Work) { throw 'Owner consumption requires a new work directory.' }
  New-Item -ItemType Directory -Path $Work | Out-Null
  foreach ($language in @('uk','en')) {
    $planOutput = Join-Path $Work ('plan-only-' + $language)
    $plan = & $kitPython -I -B -S -X utf8 $setup --kit $Kit --output $planOutput --ui-language $language 2>&1
    if ($LASTEXITCODE -ne 0) { throw 'The actual owner plan failed.' }
    $plan | Set-Content -LiteralPath (Join-Path $Evidence ('owner-plan-' + $language + '.txt')) -Encoding utf8
    if (Test-Path -LiteralPath $planOutput) { throw 'The owner plan created an installation.' }
    $title = if ($language -eq 'uk') { 'Resonance: встановлення окремого MusicGen для особистого некомерційного використання' } else { 'Resonance: separate MusicGen setup for personal noncommercial use' }
    if (($plan -join [System.Environment]::NewLine).IndexOf($title, [System.StringComparison]::Ordinal) -lt 0) { throw 'The owner plan did not use the selected language.' }
  }
  # Exercise the same explicit acquisition flow as the owner's command.
  & $kitPython -I -B -S -X utf8 $setup --kit $Kit --download --accept-personal-noncommercial --output $installation --ui-language uk 2>&1 | Tee-Object (Join-Path $Evidence 'owner-setup-download.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The actual explicit owner MusicGen download/setup failed.' }
  if (-not (Test-Path -LiteralPath (Join-Path $installation 'local-model.json') -PathType Leaf)) { throw 'The owner setup did not publish its complete manifest.' }
  $audioSetup = Join-Path $bundle 'tools/audio-setup/setup_local_audio.py'
  & $installed -I -B -X utf8 $audioSetup --output $audio --language uk --download 2>&1 | Tee-Object (Join-Path $Evidence 'owner-full-audio-setup.txt')
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $ffmpeg -PathType Leaf)) { throw 'The shipped reviewed FULL9.1 setup failed.' }
  @{ status='PREPARED'; application_commit=$coreState.application_commit; model_manifest_sha256=(Get-FileHash -LiteralPath (Join-Path $installation 'local-model.json') -Algorithm SHA256).Hash.ToLowerInvariant(); kit_manifest_sha256=(Get-FileHash -LiteralPath (Join-Path $Kit 'musicgen-kit.json') -Algorithm SHA256).Hash.ToLowerInvariant(); setup='actual shipped download with explicit acceptance'; model_inference='NOT_RUN' } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Evidence 'owner-prepared.json') -Encoding utf8
} else {
  $prepared = Get-Content -LiteralPath (Join-Path $Evidence 'owner-prepared.json') -Raw | ConvertFrom-Json
  if ($prepared.status -ne 'PREPARED' -or (Get-FileHash -LiteralPath (Join-Path $installation 'local-model.json') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.model_manifest_sha256 -or (Get-FileHash -LiteralPath (Join-Path $Kit 'musicgen-kit.json') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.kit_manifest_sha256) { throw 'The complete owner installation changed before consumption.' }
  $programs = @()
  foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) { $programs += Join-Path $bundle $relative }
  foreach ($root in @($Kit,$installation,$moved)) {
    foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe')) { $programs += Join-Path $root $relative }
  }
  $programs += @($ffmpeg, (Join-Path $audio 'runtime/ffprobe.exe'))
  $programs = @($programs | ForEach-Object { [System.IO.Path]::GetFullPath($_) } | Sort-Object -Unique)
  if ($programs.Count -ne 12) { throw 'The exact firewall program inventory changed.' }
  $rules = @()
  $profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
  try {
    Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
    if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'The owner engine gate requires enabled native firewall profiles.' }
    foreach ($direction in @('Inbound','Outbound')) {
      foreach ($program in $programs) {
        $rule = 'resonance-musicgen-owner-' + [Guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
        $rules += $rule
      }
    }
    $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
    if ($active.Count -ne 2 * $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The owner engine firewall rules are not active.' }
    foreach ($direction in @('Inbound','Outbound')) {
      $selected = @($active | Where-Object { $_.Direction -eq $direction })
      $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
      if ($selected.Count -ne $programs.Count -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'The actual owner runtime firewall paths differ.' }
    }
    $firewall = Join-Path $Evidence 'owner-firewall.json'
    @{ status='APPLIED'; programs=$programs; directions=@('Inbound','Outbound'); profiles_enabled=@('Domain','Private','Public'); active_rule_count=$active.Count } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $firewall -Encoding utf8
    $output = Join-Path $Evidence 'consumer'
    & $installed -I -B -X utf8 $consumer --source-root $ApplicationCheckout --qualification-root $QualificationRoot --qualification-commit $QualificationCommit --bundle $bundle --kit $Kit --installation $installation --moved $moved --library $library --output $output --ffmpeg $ffmpeg --source-proof $coreState.source_proof --source-proof-sha256 $coreState.source_proof_sha256 --firewall-report $firewall
    if ($LASTEXITCODE -ne 0) { throw 'The actual moved owner-kit render failed.' }
    $owner = Get-Content -LiteralPath (Join-Path $output 'owner.json') -Raw | ConvertFrom-Json
    if ($owner.status -ne 'PASS') { throw 'The owned consumer has not accepted the actual result.' }
  } finally {
    foreach ($rule in $rules) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
    foreach ($profile in $profilesBefore) { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction SilentlyContinue }
  }
  & $prepareCore -ApplicationCheckout $ApplicationCheckout -Work $CoreWork -Evidence $CoreEvidence -Stage Verify
  if ($LASTEXITCODE -ne 0) { throw 'The final full source-wheel verification failed.' }
  @{ status='PASS'; application_commit=$coreState.application_commit; application_tree=$coreState.application_tree; core_python='3.11.18'; model_python='3.11.9'; registration='PASS'; same_profile_after_move='PASS'; actual_musicgen_inference='PASS'; frames=96000; sample_rate=48000; seconds=2; owner_receipt_sha256=(Get-FileHash -LiteralPath (Join-Path $output 'owner.json') -Algorithm SHA256).Hash.ToLowerInvariant(); source_proof_after_sha256=(Get-FileHash -LiteralPath (Join-Path $CoreEvidence 'source-wheel-after.json') -Algorithm SHA256).Hash.ToLowerInvariant(); private_kit_handoff='SEPARATE_DRAFT_ONLY_PUBLISHER_REQUIRED'; listening='NOT_RUN'; long_form_generation='NOT_RUN' } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Evidence 'qualification.json') -Encoding utf8
}
