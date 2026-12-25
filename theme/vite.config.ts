import { cp, readdir, rm } from 'node:fs/promises';
import { join } from 'node:path';
import react from '@vitejs/plugin-react';
import { keycloakify } from 'keycloakify/vite-plugin';
import { defineConfig } from 'vite';

/* What does not go into the page source. Keycloakify writes everything that Keycloak offers to
   FreeMarker, for example the internal logout address of the gate or the ID of the login session. */
const EXCLUSIONS = `
<#if areSamePath(path, ["client"]) && !["clientId", "name", "baseUrl"]?seq_contains(key)>
  <#continue>
</#if>
<#if areSamePath(path, ["authenticationSession"]) && key != "authSessionIdHash">
  <#continue>
</#if>
<#if areSamePath(path, ["social"]) && key != "providers">
  <#continue>
</#if>
<#if areSamePath(path, []) && key == "themeResources">
  <#continue>
</#if>`;

const FONTS = 'node_modules/@fontsource-variable';
const STATIC_FONTS = 'node_modules/@fontsource';
const LATIN = 'ibm-plex-sans/files/ibm-plex-sans-latin-wght-normal.woff2';

/** Runs after Keycloakify has written the themes and before it packs them; `project` is this directory. */
async function finish(project: string, themes: string) {
  const fonts = join(project, FONTS);
  for (const theme of await readdir(themes)) {
    const login = join(themes, theme, 'login');
    // Parts of the standard theme that our pages never load, and texts in other languages.
    for (const unused of ['resources-common', 'css', 'img'])
      await rm(join(login, 'resources', unused), { recursive: true, force: true });
    for (const file of await readdir(join(login, 'messages')))
      if (file !== 'messages_en.properties') await rm(join(login, 'messages', file));
    for (const packages of [fonts, join(project, STATIC_FONTS)])
      for (const font of await readdir(packages))
        await cp(
          join(packages, font, 'LICENSE'),
          join(login, 'resources', 'licenses', `${font}.txt`),
        );
  }
  // The account pages and the mails are plain files, used as they are.
  await cp(join(project, 'static'), themes, { recursive: true });
  const accountFonts = join(themes, 'uye', 'account', 'resources', 'fonts');
  await cp(join(fonts, LATIN), join(accountFonts, 'ibm-plex-sans.woff2'));
  await cp(join(fonts, 'ibm-plex-sans', 'LICENSE'), join(accountFonts, 'ibm-plex-sans.txt'));
}

export default defineConfig({
  plugins: [
    react(),
    keycloakify({
      themeName: ['uye', 'lexikon', 'uyepress', 'uyeradio'],
      accountThemeImplementation: 'none',
      keycloakVersionTargets: { '22-to-25': false, 'all-other-versions': 'uye-theme.jar' },
      kcContextExclusionsFtl: EXCLUSIONS,
      // Keycloakify calls this from the directory that becomes the jar.
      postBuild: ({ projectDirPath }) => finish(projectDirPath, join(process.cwd(), 'theme')),
    }),
  ],
  build: { target: 'es2023', assetsInlineLimit: 0 },
});
