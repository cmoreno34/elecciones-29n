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
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `elec29n_r${st.round}.json`;
      document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 5000);
      if (withBase) st.baseSent = true;
      log(`ronda ${st.round}: ${fetched} provincias Congreso, ${Object.keys(out.sen).length} Senado, ${(blob.size / 1e6).toFixed(1)} MB, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
    } catch (e) { log('ERROR ' + e); }
    finally { st.busy = false; }
  }
  st.runRound = round;
  st.start = (ms = 180000) => { clearInterval(st.timer); st.timer = setInterval(() => round(false), ms); round(false); return 'loop cada ' + ms / 1000 + ' s'; };
  st.stop = () => { clearInterval(st.timer); return 'parado'; };
  return 'collector listo';
})();
