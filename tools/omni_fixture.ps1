# Disposable Windows UI Automation fixture. No external connections or user files.
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form
$f.Text = "NEXUS test surface $PID"
$f.ClientSize = [Drawing.Size]::new(520,310)
$f.StartPosition = "CenterScreen"
$f.Font = [Drawing.Font]::new('Segoe UI',13)
function Add-TestControl($type,$text,$x,$y,$w=140) {
    $c = New-Object "Windows.Forms.$type"
    $c.Text = $text
    $c.SetBounds($x,$y,$w,38)
    $f.Controls.Add($c)
    $c
}
$b = Add-TestControl Button 'Calibrate' 16 10
$status = Add-TestControl Label 'Ready' 22 64 400
$b.Add_Click({$status.Text = 'Aligned  main.py SyntaxError'})
$null = Add-TestControl Label 'Sample' 30 120
$null = Add-TestControl Label 'Count' 245 120
$null = Add-TestControl Label 'Blue' 30 165
$null = Add-TestControl Label '17' 245 165
$null = Add-TestControl Label 'Red' 30 210
$null = Add-TestControl Label '26' 245 210
$f.Add_Shown({$f.Activate()})
$timer = New-Object Windows.Forms.Timer
$timer.Interval = 75000
$timer.Add_Tick({$f.Close()})
$timer.Start()
[Windows.Forms.Application]::Run($f)
