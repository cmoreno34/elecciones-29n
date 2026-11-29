# Elecciones generales 29N · escrutinio y proyección

Dashboard: https://cmoreno34.github.io/elecciones-29n/

- `src/collector.js`: lee el escrutinio provisional oficial (resultados.29neleccionesgenerales.es) desde una pestaña del navegador, cada 3 min.
- `src/watcher.py`: recoge cada ronda, la fusiona, ejecuta la proyección y publica `docs/data/*.json`.
- `src/project.py`: proyección municipio a municipio (base 70% 2023 + 20% 2019-N + 10% 2019-A, swing jerárquico, D'Hondt 3%, Monte Carlo, sensibilidad a pesos) y Senado.
- `src/hist2019.py`: resultados municipales 2019 (Infoelectoral).

Proyección propia, no oficial.
