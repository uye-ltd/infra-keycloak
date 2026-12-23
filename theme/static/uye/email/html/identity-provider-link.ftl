<#import "template.ftl" as layout>
<@layout.request
  title=msg("uyeLinkTitle", identityProviderDisplayName)
  text=msg("uyeLinkText", identityProviderDisplayName, realmName, identityProviderContext.username)
  button=msg("uyeLinkButton")
  link=link
  lifetime=msg("uyeOnce", linkExpirationFormatter(linkExpiration))
  otherwise=msg("uyeLinkOtherwise")
/>
