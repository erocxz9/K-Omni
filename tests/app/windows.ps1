# Finds OMNI's controls through UI Automation and uses them as a person does: a mouse click where the control is on the screen,
# keys typed one by one. Reads one JSON request per line, answers with one.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
Add-Type -Namespace Omni -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr w, IntPtr dc, uint flags); [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr w, uint m, IntPtr a, IntPtr b); [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr w, uint m, IntPtr a, System.Text.StringBuilder b); [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr w, ref System.Drawing.Point p);' -ReferencedAssemblies System.Drawing
$AE = [System.Windows.Automation.AutomationElement]; $Tree = [System.Windows.Automation.TreeScope]
$All = [System.Windows.Automation.Condition]::TrueCondition
$cache = New-Object System.Windows.Automation.CacheRequest
foreach ($p in $AE::NameProperty, $AE::ControlTypeProperty, $AE::IsOffscreenProperty, $AE::IsEnabledProperty, $AE::ClassNameProperty) { $cache.Add($p) }
$Roles = @{ button = 'Button'; edit = 'Edit', 'Document'; choice = 'ComboBox'; item = 'ListItem', 'DataItem'; check = 'CheckBox'; menu = 'MenuItem'; tab = 'TabItem'; window = 'Window'; native = 'Pane' }

function Kind($e) { $e.Cached.ControlType.ProgrammaticName -replace '^ControlType\.', '' }
function Tops($id) {
  $c = New-Object System.Windows.Automation.PropertyCondition($AE::ProcessIdProperty, $id)
  @($AE::RootElement.FindAll($Tree::Children, $c))
}
function Elements($id, $window) {   # everything on screen, dialogs first: a dialog covers what is under it
  $scope = $cache.Activate()
  try {
    $found = @(); foreach ($t in Tops $id) { $found += , $t.GetUpdatedCache($cache); $found += @($t.FindAll($Tree::Descendants, $All)) }
    if ($window) {
      $w = $found | Where-Object { (Kind $_) -eq 'Window' -and $_.Cached.Name -eq $window } | Select-Object -Last 1
      if (-not $w) { return @() }
      $found = @($w) + @($w.FindAll($Tree::Descendants, $All))
    }
    @($found | Where-Object { -not $_.Cached.IsOffscreen })
  } finally { $scope.Dispose() }
}
function Get-One($r) {
  $partly = $null
  foreach ($e in Elements $r.pid $r.window) {
    if ($r.role -and (Kind $e) -notin $Roles[$r.role]) { continue }
    if ($r.enabled -and -not $e.Cached.IsEnabled) { continue }
    if (-not $r.name -or $e.Cached.Name -ceq $r.name) { return $e }   # the exact name wins
    if ($r.role -eq 'native' -and $e.Cached.ClassName -ceq $r.name) { return $e }   # a field without a name
    if (-not $partly -and -not $r.exact -and $e.Cached.Name.Contains($r.name)) { $partly = $e }
  }
  $partly
}
function Pattern($e, $name) {
  $p = $null
  if ($e.TryGetCurrentPattern(("System.Windows.Automation.$name" -as [type])::Pattern, [ref]$p)) { $p }
}
function Value($e) {
  $p = Pattern $e 'ValuePattern'; if ($p) { return $p.Current.Value }
  $p = Pattern $e 'TextPattern'; if ($p) { return $p.DocumentRange.GetText(-1) }
  if ($e.Current.NativeWindowHandle) {   # a control of Windows itself, in the folder dialog
    $text = New-Object Text.StringBuilder 2000; [void][Omni.Win]::SendMessage([IntPtr]$e.Current.NativeWindowHandle, 0x0D, [IntPtr]2000, $text); return "$text"
  }
}
# Mouse and keys go to OMNI's window as messages, so the real mouse and keyboard stay free. What lies at that place gets the
# click: a control that is covered, disabled or cut off does not react, as for a person.
function Holder($e) {
  $up = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  while (-not $e.Current.NativeWindowHandle) { $e = $up.GetParent($e) }
  [IntPtr]$e.Current.NativeWindowHandle
}
function Click($e, [switch]$box, [switch]$right) {   # -box: on the tick box at the start of a row, not on its text
  $b = $e.Current.BoundingRectangle; $window = Holder $e
  $at = New-Object System.Drawing.Point ([int]($b.X + $(if ($box) { $b.Height } else { $b.Width }) / 2)), ([int]($b.Y + $b.Height / 2))
  [void][Omni.Win]::ScreenToClient($window, [ref]$at); $where = [IntPtr](($at.Y -shl 16) -bor ($at.X -band 0xffff))
  $down, $up, $held = if ($right) { 0x204, 0x205, 2 } else { 0x201, 0x202, 1 }   # no move before it: Windows would report at once that the pointer left
  [void][Omni.Win]::PostMessage($window, $down, [IntPtr]$held, $where); [void][Omni.Win]::PostMessage($window, $up, [IntPtr]0, $where)
}
function Key($window, $key) { foreach ($message in 0x100, 0x101) { [void][Omni.Win]::PostMessage($window, $message, [IntPtr]$key, [IntPtr]1) } }
function Write-Into($e, $text) {   # click the field, empty it, type
  Click $e; $window = Holder $e; Start-Sleep -Milliseconds 100
  Key $window 0x23; for ($i = "$(Value $e)".Length; $i -gt 0; $i--) { Key $window 0x08 }
  for ($i = 0; $i -lt 20 -and (Value $e); $i++) { Start-Sleep -Milliseconds 50 }   # a letter that follows a key too closely is lost
  foreach ($c in $text.ToCharArray()) { [void][Omni.Win]::PostMessage($window, 0x102, [IntPtr][int]$c, [IntPtr]1); Start-Sleep -Milliseconds 5 }
  for ($i = 0; $i -lt 20 -and (Value $e) -cne $text; $i++) { Start-Sleep -Milliseconds 100 }
  if ((Value $e) -cne $text) { throw "the field shows '$(Value $e)' after typing '$text'" }
}
function Run($r) {   # lists come back as @{ list = ... }: PowerShell would turn a list of one into its item
  if ($r.op -eq 'texts') {
    return @{ list = @(foreach ($e in Elements $r.pid $r.window) { "$(Kind $e): $($e.Cached.Name)"; if ((Kind $e) -in 'Edit', 'Document') { "  = $(Value $e)" } }) }
  }
  if ($r.op -eq 'windows') { return @{ list = @(Tops $r.pid | Where-Object { -not $_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Width -gt 200 } | ForEach-Object { $_.Current.Name }) } }
  if ($r.op -eq 'tray') {   # the icon by the clock, or behind the small arrow there
    $named = New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, $r.name)
    foreach ($again in 1, 2) {
      foreach ($class in 'Shell_TrayWnd', 'TopLevelWindowForOverflowXamlIsland') {
        $bar = $AE::RootElement.FindFirst($Tree::Children, (New-Object System.Windows.Automation.PropertyCondition($AE::ClassNameProperty, $class)))
        $icon = if ($bar) { $bar.FindAll($Tree::Descendants, $named) | Where-Object { $_.Current.AutomationId -eq 'NotifyItemIcon' } | Select-Object -First 1 }
        if ($icon) { (Pattern $icon 'InvokePattern').Invoke(); return $true }
      }
      $arrow = $AE::RootElement.FindFirst($Tree::Children, (New-Object System.Windows.Automation.PropertyCondition($AE::ClassNameProperty, 'Shell_TrayWnd'))).FindAll($Tree::Descendants, $All) |
        Where-Object { $_.Current.AutomationId -eq 'SystemTrayIcon' -and $_.Current.Name -like '*idden*' } | Select-Object -First 1
      if ($arrow) { $p = Pattern $arrow 'TogglePattern'; if ($p) { $p.Toggle() } else { (Pattern $arrow 'InvokePattern').Invoke() }; Start-Sleep -Milliseconds 700 }
    }
    return $null
  }
  if ($r.op -eq 'modules') { return @{ list = @((Get-Process -Id $r.pid).Modules.ModuleName) } }
  if ($r.op -eq 'picture') {
    $w = Tops $r.pid | Where-Object { $_.Current.BoundingRectangle.Width -gt 200 } | Select-Object -First 1
    if (-not $w) { return $false }
    $b = $w.Current.BoundingRectangle; $bmp = New-Object Drawing.Bitmap ([int]$b.Width), ([int]$b.Height); $g = [Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc(); [void][Omni.Win]::PrintWindow([IntPtr]$w.Current.NativeWindowHandle, $dc, 2); $g.ReleaseHdc($dc)   # this window only, never what lies over it
    $bmp.Save($r.file); $g.Dispose(); $bmp.Dispose(); return $true
  }
  $e = Get-One $r
  if (-not $e) { return $null }
  switch ($r.op) {
    'find' { }
    'value' { return @{ value = [string](Value $e) } }
    'press' { Click $e }
    'context' { Click $e -right }
    'set' { Write-Into $e $r.text }
    'enter' { Key (Holder $e) 0x0D }
    'close' { [void][Omni.Win]::PostMessage((Holder $e), 0x10, [IntPtr]0, [IntPtr]0) }   # what the X in the title bar sends
    'toggle' {
      $tick = Pattern $e 'TogglePattern'; $before = $tick.Current.ToggleState; Click $e -box
      for ($i = 0; $i -lt 10 -and $tick.Current.ToggleState -eq $before; $i++) { Start-Sleep -Milliseconds 100 }
      if ($tick.Current.ToggleState -eq $before) { throw "the tick of '$($r.name)' did not change" }
    }
    'pick' {   # open the drop-down list, click the entry
      Click $e; Start-Sleep -Milliseconds 700
      $row = Elements $r.pid $null | Where-Object { (Kind $_) -eq 'ListItem' -and $_.Cached.Name -ceq $r.text } | Select-Object -Last 1
      if (-not $row) { throw "'$($r.name)' has no entry '$($r.text)'" }
      Click $row; Start-Sleep -Milliseconds 300
      if ((Value $e) -cne $r.text) { throw "'$($r.name)' shows '$(Value $e)', not '$($r.text)'" }
    }
  }
  return @{ name = $e.Cached.Name }
}
while ($null -ne ($line = [Console]::In.ReadLine())) {
  try { $answer = @{ ok = (Run ($line | ConvertFrom-Json)) } }
  catch { $answer = @{ error = "$($_.Exception.Message)" } }
  [Console]::Out.WriteLine(($answer | ConvertTo-Json -Compress -Depth 5))
}
