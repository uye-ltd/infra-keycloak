<#import "template.ftl" as layout>
<@layout.request
  title=msg("uyeResetTitle")
  text=msg("uyeResetText", realmName)
  button=msg("uyeResetButton")
  link=link
  lifetime=msg("uyeOnce", linkExpirationFormatter(linkExpiration))
  otherwise=msg("uyeResetOtherwise")
/>
