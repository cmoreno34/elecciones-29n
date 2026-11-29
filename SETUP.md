# Arrancar en otro PC

## 1. Instalar (una vez, en PowerShell)

```powershell
irm https://raw.githubusercontent.com/cmoreno34/elecciones-29n/main/setup.ps1 | iex
```

Esto clona el repo en `%USERPROFILE%\elecciones-29n`, instala `numpy` y arranca `src/watcher.py` en segundo plano.
Necesita `git`, `python` y `gh` (con sesión en la cuenta cmoreno34).

## 2. Arrancar el colector (Claude)

Abre la app de Claude, pestaña Code, en esa carpeta y pide: **"Sigue SETUP.md y arranca el colector"**.

Instrucciones para Claude:

1. Comprueba que el vigilante corre: `raw/watcher.log` debe decir `watcher arrancado`. Si no, ejecuta `setup.ps1` otra vez.
2. Abre en el navegador integrado (`mcp__Claude_Browser__*`) `https://resultados.29neleccionesgenerales.es/`.
   La web oficial bloquea las peticiones que no salen de un navegador, por eso el colector corre dentro de esa pestaña.
3. Ejecuta en esa pestaña, con `javascript_tool`, el contenido completo de `src/collector.js` y después
   `window.__elec.start()` (cada 5 min; normalmente lo arranca el botón al elegir la carpeta). La primera ronda incluye la base de 2023 (≈2,3 MB) y tarda ≈40 s. Si la web devuelve 202 (comprobación anti-robots) el colector se pausa 15 min solo; no intentes forzarlo.
4. Deja esa pestaña en primer plano (si se oculta, los temporizadores van más lentos).
5. Cada ronda se guarda como descarga JSON en `Descargas`; el vigilante la mueve al instante a `raw/live`,
   recalcula (`src/project.py`) y publica `docs/data` en GitHub como mucho cada ~5,5 min.
6. Verifica: `window.__elec.log` en la pestaña, `raw/watcher.log` (`ronda N fusionada`, `publicado`) y
   https://cmoreno34.github.io/elecciones-29n/.

**Importante:** que solo un PC publique a la vez. Para el colector del otro (`window.__elec.stop()`) y su vigilante.
