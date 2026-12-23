<#import "template.ftl" as layout>
<@layout.request
  title=msg("uyeNewAddressTitle")
  text=msg("uyeNewAddressText", realmName, newEmail)
  button=msg("uyeNewAddressButton")
  link=link
  lifetime=msg("uyeOnce", linkExpirationFormatter(linkExpiration))
  otherwise=msg("uyeNewAddressOtherwise")
/>
