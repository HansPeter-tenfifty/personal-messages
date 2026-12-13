$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$runtime = $PWD.Path
$data = Join-Path $env:LOCALAPPDATA 'WhatsApp Bridge'
$store = Join-Path $data 'store'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$taskName = 'WhatsApp Bridge ' + $identity.User.Value
$qrPath = Join-Path $store 'pairing-qr.png'

$form = New-Object Windows.Forms.Form
$form.Text = 'Personal Messages'
$form.ClientSize = [Drawing.Size]::new(390, 430)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false

$status = New-Object Windows.Forms.Label
$status.SetBounds(25, 30, 340, 70)
$status.TextAlign = 'MiddleCenter'
$status.Font = [Drawing.Font]::new('Segoe UI', 11)
$form.Controls.Add($status)

$picture = New-Object Windows.Forms.PictureBox
$picture.SetBounds(67, 110, 256, 256)
$picture.SizeMode = 'Zoom'
$picture.AccessibleName = 'WhatsApp pairing QR code'
$form.Controls.Add($picture)

$toggle = New-Object Windows.Forms.Button
$toggle.SetBounds(135, 378, 120, 35)
$form.Controls.Add($toggle)
$form.AcceptButton = $toggle

function Test-Connected {
    try {
        $request = [Net.HttpWebRequest]::Create('http://127.0.0.1:8080/api/status')
        $request.Proxy = $null
        $request.Timeout = 400
        $response = $request.GetResponse()
        try { return [int]$response.StatusCode -eq 204 } finally { $response.Dispose() }
    } catch { return $false }
}

function Set-PairingPicture($code) {
    $previous = $picture.Image
    $picture.Image = $code
    if ($null -ne $previous) { $previous.Dispose() }
}

function Update-View {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if (!$task -or $task.State -eq 'Disabled') {
        $status.Text = 'Start sync to link your phone or reconnect an existing pairing.'
        $toggle.Text = 'Start Sync'
        Set-PairingPicture $null
    } elseif (Test-Connected) {
        $status.Text = 'Connected. Sync continues in the background when you close this window.'
        $toggle.Text = 'Pause Sync'
        Set-PairingPicture $null
    } else {
        $toggle.Text = 'Pause Sync'
        $qr = Get-Item -LiteralPath $qrPath -ErrorAction SilentlyContinue
        if ($qr -and ([DateTime]::UtcNow - $qr.LastWriteTimeUtc).TotalSeconds -lt 60) {
            try {
                $bytes = [IO.File]::ReadAllBytes($qr.FullName)
                $stream = [IO.MemoryStream]::new($bytes)
                try {
                    $image = [Drawing.Image]::FromStream($stream)
                    try { Set-PairingPicture ([Drawing.Bitmap]::new($image)) } finally { $image.Dispose() }
                } finally { $stream.Dispose() }
                $status.Text = 'On your phone, open WhatsApp > Linked Devices > Link a Device and scan this code.'
                return
            } catch [IO.IOException] { }
              catch [ArgumentException] { }
        }
        Set-PairingPicture $null
        $status.Text = 'Waiting for WhatsApp to provide a pairing code...'
    }
}

$toggle.Add_Click({
    $toggle.Enabled = $false
    try {
        if ($toggle.Text -eq 'Pause Sync') {
            Disable-ScheduledTask -TaskName $taskName | Out-Null
            if ((Get-ScheduledTask -TaskName $taskName).State -eq 'Running') {
                Stop-ScheduledTask -TaskName $taskName
            }
        } else {
            $bridge = Join-Path $runtime 'whatsapp-bridge.exe'
            if (!(Test-Path -LiteralPath $bridge) -or !(Test-Path -LiteralPath (Join-Path $runtime 'python\python.exe'))) {
                throw 'Extract the whole ZIP before opening Personal Messages.exe.'
            }
            New-Item -ItemType Directory -Force -Path $store | Out-Null
            [IO.File]::WriteAllText((Join-Path $data 'runtime-path.txt'), $runtime)
            $action = New-ScheduledTaskAction -Execute $bridge -WorkingDirectory $data
            $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
            $principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
            $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
                -RestartCount 999 -RestartInterval ([TimeSpan]::FromMinutes(1)) -MultipleInstances IgnoreNew `
                -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
            Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
                -Principal $principal -Settings $settings -Force | Out-Null
            Enable-ScheduledTask -TaskName $taskName | Out-Null
            Start-ScheduledTask -TaskName $taskName
        }
    } catch {
        [Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Personal Messages') | Out-Null
    } finally {
        $toggle.Enabled = $true
        Update-View
    }
})

$timer = New-Object Windows.Forms.Timer
$timer.Interval = 1500
$timer.Add_Tick({ Update-View })
$form.Add_FormClosed({ $timer.Stop(); Set-PairingPicture $null })
Update-View
$timer.Start()
[Windows.Forms.Application]::Run($form)
