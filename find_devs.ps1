
Get-PnpDevice -PresentOnly | Select-Object Status, Class, FriendlyName, InstanceId | Where-Object { .InstanceId -match '04FC|HID|USB' } | Format-Table -AutoSize
