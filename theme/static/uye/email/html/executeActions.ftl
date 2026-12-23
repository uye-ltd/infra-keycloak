<#import "template.ftl" as layout>
<#-- The invitation, and any mail in which the administrator asks for something. -->
<#assign actions><#list requiredActions![] as action>${msg("requiredAction.${action}")}<#sep>, </#sep></#list></#assign>
<@layout.request
  title=msg("uyeSetupTitle")
  text=msg("uyeSetupText", realmName, actions?markup_string)
  button=msg("uyeSetupButton")
  link=link
  lifetime=msg("uyeLifetime", linkExpirationFormatter(linkExpiration))
  otherwise=msg("uyeSetupOtherwise")
/>
