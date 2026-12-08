Add-MpPreference -ExclusionPath "D:\projects\im-relay\agent\.venv310\Lib\site-packages\ntwork\wc"
Add-MpPreference -ExclusionPath "C:\WXWork"
Add-MpPreference -ExclusionPath "C:\Users\zycbs\AppData\Local\YunshuChat"
Copy-Item "C:\Users\zycbs\AppData\Local\YunshuChat\versions\0365f794cfbe35db\runtime\python\Lib\site-packages\ntwork\wc\helper_4.0.8.6027.dat" -Destination "D:\projects\im-relay\agent\.venv310\Lib\site-packages\ntwork\wc\helper_4.0.8.6027.dat" -Force
Set-Content -LiteralPath "C:\Users\zycbs\AppData\Local\Temp\zhanlu\exclusion_done.txt" -Value "ok"