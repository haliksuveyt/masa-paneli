# Medya + ses yardımcısı. Sunucunun alt süreci olarak çalışır:
#  - stdout: her ~1 sn (ve her komuttan sonra) tek satır JSON durum
#  - stdin : komut satırları (toggle | next | prev | seek <sn> | vol <0-100> | volup | voldown | mute)
# stdin kapanınca ya da sunucu süreci ölünce kendiliğinden çıkar.
# Tek seferlik deneme: powershell -File media.ps1 -Once
param([int]$ParentPid = 0, [switch]$Once)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) {
  $task = $asTaskGeneric.MakeGenericMethod($t).Invoke($null, @($op))
  if ($task.Wait(3000)) { return $task.Result }
}

Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
  int f(); int g(); int h(); int i();
  int SetMasterVolumeLevelScalar(float fLevel, Guid pguidEventContext);
  int j();
  int GetMasterVolumeLevelScalar(out float pfLevel);
  int k(); int l(); int m(); int n();
  int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid pguidEventContext);
  int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public static class PanelAudio {
  static IAudioEndpointVolume Vol() {
    var en = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
    IMMDevice dev; Marshal.ThrowExceptionForHR(en.GetDefaultAudioEndpoint(0, 1, out dev));
    IAudioEndpointVolume v; var id = typeof(IAudioEndpointVolume).GUID;
    Marshal.ThrowExceptionForHR(dev.Activate(ref id, 23, 0, out v));
    return v;
  }
  public static float Volume {
    get { float v; Marshal.ThrowExceptionForHR(Vol().GetMasterVolumeLevelScalar(out v)); return v; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMasterVolumeLevelScalar(Math.Max(0f, Math.Min(1f, value)), Guid.Empty)); }
  }
  public static bool Mute {
    get { bool m; Marshal.ThrowExceptionForHR(Vol().GetMute(out m)); return m; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMute(value, Guid.Empty)); }
  }
}
'@

[void][Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
[void][Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType = WindowsRuntime]
$mgrT  = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
$propT = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]
$rasT  = [Windows.Storage.Streams.IRandomAccessStreamWithContentType]
$mgr = Await ($mgrT::RequestAsync()) $mgrT

$script:lastKey = $null
$script:artTries = 0
# PowerShell 5.1 OpenReadAsync sonucunu çıplak __ComObject olarak verir; doğrudan
# AsStreamForRead($ras) aşırı yükleme bulamaz. Yansımayla çağırınca CLR arayüze çevirir.
$asStreamForRead = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead',
  [type[]]@([Windows.Storage.Streams.IInputStream]))

function Get-Art($props) {
  try {
    if (-not $props.Thumbnail) { return '' }
    $ras = Await ($props.Thumbnail.OpenReadAsync()) $rasT
    if (-not $ras) { return '' }
    $st = $asStreamForRead.Invoke($null, @($ras))
    $ms = New-Object IO.MemoryStream
    $st.CopyTo($ms); $st.Dispose()
    if ($ms.Length -gt 2MB) { return '' }
    return [Convert]::ToBase64String($ms.ToArray())
  } catch { return '' }
}

function Get-State {
  $o = [ordered]@{ ok = $false }
  try { $o.vol = [int][Math]::Round([PanelAudio]::Volume * 100); $o.muted = [PanelAudio]::Mute } catch { $o.vol = $null }
  try {
    $s = $mgr.GetCurrentSession()
    if ($s) {
      $p  = Await ($s.TryGetMediaPropertiesAsync()) $propT
      $pb = $s.GetPlaybackInfo()
      $tl = $s.GetTimelineProperties()
      $status = "$($pb.PlaybackStatus)"
      $end = $tl.EndTime.TotalSeconds
      $pos = $tl.Position.TotalSeconds
      if ($status -eq 'Playing') { $pos += ([DateTimeOffset]::Now - $tl.LastUpdatedTime).TotalSeconds }
      if ($end -gt 0) { $pos = [Math]::Max(0, [Math]::Min($pos, $end)) }
      $o.ok = $true; $o.title = $p.Title; $o.artist = $p.Artist; $o.album = $p.AlbumTitle
      $o.app = $s.SourceAppUserModelId; $o.status = $status
      $o.pos = [Math]::Round($pos, 1); $o.end = [Math]::Round($end, 1)
      $o.can_seek = [bool]$pb.Controls.IsPlaybackPositionEnabled
      $key = "$($o.app)|$($o.title)|$($o.artist)"
      $o.key = $key
      # Kapak bazen başlıktan birkaç sn sonra gelir: boşsa aynı parça için 8 kez daha dene.
      if ($key -ne $script:lastKey) { $script:lastKey = $key; $script:artTries = 0; $o.art = Get-Art $p; if (-not $o.art) { $script:artTries = 1 } }
      elseif ($script:artTries -gt 0 -and $script:artTries -lt 9) { $a = Get-Art $p; if ($a) { $o.art = $a; $script:artTries = 0 } else { $script:artTries++ } }
    }
  } catch { $o.err = "$($_.Exception.Message)" }
  return $o
}

function Invoke-Cmd([string]$line) {
  $parts = $line.Trim().Split(' ', 2)
  $s = $mgr.GetCurrentSession()
  switch ($parts[0]) {
    'toggle'  { if ($s) { [void](Await ($s.TryTogglePlayPauseAsync()) ([bool])) } }
    'next'    { if ($s) { [void](Await ($s.TrySkipNextAsync()) ([bool])) } }
    'prev'    { if ($s) { [void](Await ($s.TrySkipPreviousAsync()) ([bool])) } }
    'seek'    { if ($s) { [void](Await ($s.TryChangePlaybackPositionAsync([long]([double]$parts[1] * 1e7))) ([bool])) } }
    'vol'     { [PanelAudio]::Volume = [double]$parts[1] / 100; if ([PanelAudio]::Mute) { [PanelAudio]::Mute = $false } }
    'volup'   { [PanelAudio]::Volume = [PanelAudio]::Volume + 0.04 }
    'voldown' { [PanelAudio]::Volume = [PanelAudio]::Volume - 0.04 }
    'mute'    { [PanelAudio]::Mute = -not [PanelAudio]::Mute }
  }
}

function Emit { [Console]::Out.WriteLine((Get-State | ConvertTo-Json -Compress)); [Console]::Out.Flush() }

if ($Once) { Emit; exit }

$stdin = New-Object IO.StreamReader([Console]::OpenStandardInput())
$pending = $stdin.ReadLineAsync()
$last = [DateTime]::MinValue
while ($true) {
  $force = $false
  while ($pending.IsCompleted) {
    $line = $pending.Result
    if ($null -eq $line) { exit }           # sunucu stdin'i kapattı
    try { Invoke-Cmd $line } catch { }
    $force = $true
    $pending = $stdin.ReadLineAsync()
  }
  if ($force) { Start-Sleep -Milliseconds 150 }  # uygulamanın durumu güncellensin
  if ($force -or ([DateTime]::Now - $last).TotalMilliseconds -ge 1000) {
    Emit; $last = [DateTime]::Now
    if ($ParentPid -gt 0 -and -not (Get-Process -Id $ParentPid -ErrorAction SilentlyContinue)) { exit }
  }
  Start-Sleep -Milliseconds 80
}
