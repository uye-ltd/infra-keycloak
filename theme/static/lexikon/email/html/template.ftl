<#-- The frame of the mails that a login to Lexikon sends. The mails themselves and what is not said
     here come from the theme uye; see its template.ftl for the rules. -->
<#assign font="font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;">

<#macro emailLayout>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>Lexikon</title>
<style>.card a{color:#5b3df5}.card p{margin:0 0 14px}</style>
</head>
<body style="margin:0;padding:0;background:#f1effa">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#f1effa" style="background:#f1effa"><tr><td align="center" style="padding:28px 10px 36px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;text-align:left">
<tr><td style="${font}padding:0 4px 16px;color:#17132b;font-size:26px;line-height:30px;font-weight:bold">Lexikon</td></tr>
<tr><td class="card" bgcolor="#ffffff" style="${font}padding:28px 24px 30px;background:#fff;border:2px solid #17132b;border-radius:24px;color:#17132b;font-size:16px;line-height:25px">
<#nested>
</td></tr>
<tr><td style="${font}padding:16px 4px 0;color:#5a5675;font-size:13px;line-height:20px">${msg("lexikonAccount")} ${msg("uyeAutomatic")}</td></tr>
</table></td></tr></table>
</body>
</html>
</#macro>

<#macro request title text button link lifetime otherwise>
<@emailLayout>
<h1 style="margin:0 0 14px;font-size:26px;line-height:32px;font-weight:bold">${title}</h1>
<p style="margin:0 0 22px">${text}</p>
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td bgcolor="#5b3df5" style="background:#5b3df5;border-radius:24px"><a href="${link}" style="${font}display:inline-block;padding:13px 26px;color:#fff;font-size:16px;line-height:22px;font-weight:bold;text-decoration:none">${button}</a></td></tr></table>
<p style="margin:22px 0 0">${lifetime}</p>
<p style="margin:12px 0 0">${otherwise}</p>
<p style="margin:22px 0 0;padding-top:16px;border-top:1px solid #d4d0ea;color:#5a5675;font-size:13px;line-height:20px">${msg("uyeNoButton")}<br><a href="${link}" style="color:#5b3df5;word-break:break-all">${link}</a></p>
</@emailLayout>
</#macro>
