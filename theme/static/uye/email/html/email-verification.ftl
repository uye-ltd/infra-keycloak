<#import "template.ftl" as layout>
<@layout.request
  title=msg("uyeConfirmTitle")
  text=msg("uyeConfirmText", realmName)
  button=msg("uyeConfirmButton")
  link=link
  lifetime=msg("uyeOnce", linkExpirationFormatter(linkExpiration))
  otherwise=msg("uyeConfirmOtherwise")
/>
