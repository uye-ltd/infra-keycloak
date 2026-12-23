<#-- Mail is written the way mail has to be: tables, inline styles, no pictures, no web fonts.
     Text goes through msg() without ?no_esc, so FreeMarker escapes everything in it. -->
<#assign font="font-family:Verdana,'DejaVu Sans',sans-serif;">

<#-- The frame. Every mail of Keycloak uses it, also those that keep the standard text. -->
<#macro emailLayout>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>UYE</title>
<style>.card a{color:#000}.card p{margin:0 0 14px}</style>
</head>
<body style="margin:0;padding:0;background:#000">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#000000" style="background:#000"><tr><td align="center" style="padding:28px 10px 36px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;text-align:left">
<tr><td style="${font}padding:0 4px 16px;color:#f5deb3;font-size:24px;line-height:28px;font-weight:bold">&gt;UYE.</td></tr>
<tr><td class="card" bgcolor="#f5deb3" style="${font}padding:28px 20px 30px;background:#f5deb3;color:#000;font-size:16px;line-height:25px">
<#nested>
</td></tr>
<tr><td style="${font}padding:16px 4px 0;color:#f5deb3;font-size:13px;line-height:20px">${msg("uyeAutomatic")}</td></tr>
</table></td></tr></table>
</body>
</html>
</#macro>

<#-- One thing to do: a title, a sentence, a button, how long the link works, what to do otherwise. -->
<#macro request title text button link lifetime otherwise>
<@emailLayout>
<h1 style="margin:0 0 14px;font-size:24px;line-height:31px;font-weight:bold">${title}</h1>
<p style="margin:0 0 22px">${text}</p>
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td bgcolor="#000000" style="background:#000"><a href="${link}" style="${font}display:inline-block;padding:14px 20px;color:#f5deb3;font-size:18px;line-height:22px;font-weight:bold;text-decoration:none">${button}</a></td></tr></table>
<p style="margin:22px 0 0">${lifetime}</p>
<p style="margin:12px 0 0">${otherwise}</p>
<p style="margin:22px 0 0;padding-top:16px;border-top:1px solid #000;font-size:13px;line-height:20px">${msg("uyeNoButton")}<br><a href="${link}" style="color:#000;word-break:break-all">${link}</a></p>
</@emailLayout>
</#macro>
