// Colector que se ejecuta DENTRO de la pestaña de resultados.29neleccionesgenerales.es
// Lee el backend oficial como hace la propia web y entrega una ronda compacta como descarga
// JSON (el navegador integrado no deja hablar con localhost). Python la recoge de Descargas.
(() => {
  const B = '/backend-difu';
  const P = x => (x && typeof x === 'object' && 'pro' in x) ? x.pro : x;
  const st = window.__elec = window.__elec || { round: 0, lastEnv: {}, busy: false, baseSent: false, log: [] };
  const log = m => { st.log.push(new Date().toLocaleTimeString() + ' ' + m); st.log = st.log.slice(-50); };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const get = async u => { for (let i = 0; i < 3; i++) { try { const r = await fetch(B + u, { cache: 'no-store' }); if (r.ok) return await r.json(); } catch (e) { } await sleep(1500 * (i + 1)); } return null; };

  function compactEsc(e) {
    if (!e) return null;
    const o = { ce: P(e.censoNocheEscrutado), me: P(e.mesasEscrutadas), b: P(e.votosBlancos), n: P(e.votosNulos), v: P(e.votosValidos), t: P(e.votosTotales), p: {} };
    for (const x of e.partidos || []) {
      const v = P(x.votos); if (v) o.p[x.codigo] = v;
      if (x.candidatos && x.candidatos.length) { o.c = o.c || {}; o.c[x.codigo] = x.candidatos.map(c => [c.codigo ?? c.orden ?? null, c.nombre ?? '', P(c.votos) ?? 0, P(c.electo) ?? P(c.cargos) ?? null]); }
      const k = P(x.cargos); if (k) { o.s = o.s || {}; o.s[x.codigo] = k; }
    }
    return o;
  }
  function compactAnt(a) { // 2023 (definitivo) con el código 2026 equivalente
    if (!a || !a.length) return null;
    const e = a.find(z => z.convocatoria === '07-23') || a[0];
    const o = { ce: e.censoNocheEscrutado?.def, b: e.votosBlancos?.def, n: e.votosNulos?.def, v: e.votosValidos?.def, t: e.votosTotales?.def, p: {} };
    for (const x of e.partidos || []) { const v = x.votos?.def; if (v) o.p[x.codigo] = [v, x.enfrentamiento ?? null]; }
    return o;
  }
  function compactAv(s, f23) { // [hora, % participación, % electores informados, % 2023 a la misma hora]
    const av = (s?.avances?.avances || []).map(a => [a.hora, P(a.participacion), P(a.porcentajeElectores),
      P((a.avancesAnt || []).find(b => b.convocatoria === '07-23')?.participacion) ?? null]);
    return { n: s?.nombre, cn: s?.censoNoche, f23, av };
  }
  function unit(s, withBase) {
    const o = { c: s.codigo, n: s.nombre, l: s.nivel, cn: s.censoNoche, nm: s.numMesas, k: s.escrutinio?.cargos ?? null, cera: s.isCera || null, e: compactEsc(s.escrutinio) };
    if (s.nivel <= 70) o.pl = (s.escrutinio?.partidos || []).map(x => x.codigo);
    if (withBase) o.a = compactAnt(s.escrutinioAnt || s.escrutinio?.escrutinioAnt);
    return o;
  }

  async function round(force) {
    if (st.busy) return; st.busy = true; const t0 = Date.now();
    try {
      st.round++;
      const nom = st.nom || (st.nom = await get('/nomenclator/getNomenclator'));
      const congCircs = nom.amb.find(a => a.elec === 2).ambitos.filter(a => a.ic === 1);
      const senCircs = nom.amb.find(a => a.elec === 3).ambitos.filter(a => a.ic === 1);
      const withBase = !st.baseSent;
      const out = { __elec29n: 1, round: st.round, ts: new Date().toISOString(), withBase, cong: {}, sen: {}, nat: null };
      const nat = await get('/scope/data/getScopeData/00000000000000000000000b/1/2/1/1/30');
      out.nat = nat ? unit(nat.scope, withBase) : null;
      const provSumm = {}; for (const m of nat?.mapa || []) provSumm[m.codigo] = m.escrutinio?.envio + ':' + P(m.escrutinio?.censoNocheEscrutado);
      // avances de participación (14:00, 18:00) + participación final 2023 de residentes (pro)
      const avr = await get('/scope/data/getScopeData/00000000000000000000000b/1/2/0/1/30');
      if (avr) {
        const f23 = {}; for (const m of nat?.mapa || []) f23[m.codigo] = P(m.escrutinioAnt?.[0]?.participacion) ?? null;
        out.av = { nat: compactAv(avr.scope, P(nat?.scope?.escrutinioAnt?.[0]?.participacion) ?? null), prov: {} };
        for (const m of avr.mapa || []) out.av.prov[m.codigo] = compactAv(m, f23[m.codigo] ?? null);
      }
      let fetched = 0;
      for (const c of congCircs) {
        const key = provSumm[c.co];
        if (!force && !withBase && key !== undefined && st.lastEnv['C' + c.co] === key) continue; // sin cambios
        const d = await get(`/scope/data/getScopeData/${c.c}/1/2/1/1/90`);
        if (!d) continue;
        out.cong[c.co] = { prov: unit(d.scope, withBase), munis: (d.mapa || []).map(m => unit(m, withBase)) };
        st.lastEnv['C' + c.co] = key; fetched++;
        await sleep(250);
      }
      for (const c of senCircs) {
        const d = await get(`/scope/data/getScopeData/${c.c}/2/3/1/0`);
        if (!d) continue;
        out.sen[c.co + '_' + c.l] = unit(d.scope, withBase);
        await sleep(120);
      }
      const blob = new Blob([JSON.stringify(out)], { type: 'application/json' });
      await save(blob, `elec29n_r${String(st.round).padStart(4, '0')}.json`);
      if (withBase) st.baseSent = true;
      log(`ronda ${st.round}: ${fetched} provincias Congreso, ${Object.keys(out.sen).length} Senado, ${(blob.size / 1e6).toFixed(1)} MB, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
    } catch (e) { log('ERROR ' + e); }
    finally { st.busy = false; }
  }
  // Guardado directo en la carpeta elegida (raw\inbox); si no hay carpeta, descarga como respaldo
  async function save(blob, name) {
    if (st.dir) {
      try {
        const fh = await st.dir.getFileHandle(name, { create: true });
        const w = await fh.createWritable(); await w.write(blob); await w.close(); return;
      } catch (e) { log('fallo guardado directo: ' + e); }
    }
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 5000);
  }
  st.save = save;
  st.runRound = round;
  st.start = (ms = 180000) => { clearInterval(st.timer); st.timer = setInterval(() => round(false), ms); round(false); return 'loop cada ' + ms / 1000 + ' s'; };
  st.stop = () => { clearInterval(st.timer); return 'parado'; };
  // botón para elegir la carpeta de guardado (requiere un clic del usuario)
  if (!document.getElementById('elec-dir-btn')) {
    const b = document.createElement('button'); b.id = 'elec-dir-btn';
    b.textContent = '📁 Elegir carpeta de guardado: elec › raw › inbox';
    b.style.cssText = 'position:fixed;z-index:99999;right:16px;bottom:16px;padding:12px 16px;font:600 15px system-ui;background:#1f5eff;color:#fff;border:0;border-radius:10px;box-shadow:0 4px 16px rgba(0,0,0,.3);cursor:pointer';
    b.onclick = async () => {
      try { st.dir = await window.showDirectoryPicker({ mode: 'readwrite', id: 'elec29n' }); b.textContent = '✅ Guardando en: ' + st.dir.name; b.style.background = '#15803d'; log('carpeta elegida: ' + st.dir.name); }
      catch (e) { log('carpeta no elegida: ' + e); }
    };
    document.body.appendChild(b);
  }
  return 'collector listo';
})();
