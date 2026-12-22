/* Feasibility Desk site map.
   Primary: MapLibre GL satellite imagery (Esri World Imagery) + 3D terrain (Mapzen terrarium tiles), with everything
   outside Oman masked to the page background and a soft glowing edge along the border, panning and zoom held to Oman.
   Fallback (no WebGL2, MapLibre not loaded, or imagery tiles failing): a three.js extruded outline of Oman built from the
   inlined Natural Earth rings (window.OMAN_RINGS), so the map still works offline.
   API: SiteMap(el, opts) -> { update(sites, selectedId), select(id), overview(), resize(), mode }
     sites: [{id, name, lat, lon, html, below}]   html = label inner HTML (name + cost), below = label under the pin. */
(function () {
  "use strict";
  var OMAN_BOUNDS = [[51.95, 16.6], [59.9, 26.45]];
  var MAX_BOUNDS = [[43.5, 10.5], [68.5, 31.5]];
  var BG = "#0A0F12", ACCENT = "#8CC8E8";
  var ATTRIB_GL = "Imagery &copy; Esri, Maxar, Earthstar Geographics and the GIS User Community &middot; Terrain: Mapzen terrain tiles on AWS &middot; Border: Natural Earth &middot; MapLibre";
  var ATTRIB_3 = "Outline: Natural Earth 1:10m &middot; three.js";

  function maskGeoJSON(rings) {
    var world = [[-179.9, -85], [179.9, -85], [179.9, 85], [-179.9, 85], [-179.9, -85]];
    var holes = rings.map(function (r) {
      var c = r.slice(); var a = c[0], b = c[c.length - 1];
      if (a[0] !== b[0] || a[1] !== b[1]) c.push(a);
      return c;
    });
    return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [world].concat(holes) } };
  }
  function borderGeoJSON(rings) {
    return { type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: rings.map(function (r) {
      var c = r.slice(); c.push(r[0]); return c; }) } };
  }
  function webgl2() { try { return !!document.createElement("canvas").getContext("webgl2"); } catch (e) { return false; } }

  window.SiteMap = function (el, opts) {
    var api = { mode: "none" }, sites = [], selected = null;
    var isMobile = opts.isMobile || function () { return window.innerWidth < 1100; };
    var setMode = opts.setMode || function () {}, setAttrib = opts.setAttrib || function () {};

    // ------------------------------------------------------------------ MapLibre
    var map = null, markers = {}, fitZoom = null, glLoaded = false;
    function padding() {
      if (isMobile()) return { top: 56, bottom: 96, left: 20, right: 20 };
      var W = el.clientWidth;
      return { top: 40, bottom: 190, left: Math.min(400, W * 0.28), right: Math.min(480, W * 0.32) };
    }
    function homeCamera() {
      var mob = isMobile(), pitch = mob ? 42 : 52, bearing = mob ? -4 : -8;
      var c = map.cameraForBounds(OMAN_BOUNDS, { padding: padding(), bearing: bearing });
      if (!c) return { center: [56.9, 21.4], zoom: mob ? 4.6 : 5.4, pitch: pitch, bearing: bearing };
      // a pitched camera shows more ground at the far edge; nudge the centre north a little so the south coast stays in view
      return { center: [c.center.lng, c.center.lat + (mob ? 0 : 0.45)], zoom: c.zoom + (mob ? -0.05 : 0.15), pitch: pitch, bearing: bearing };
    }
    function startGL() {
      if (!window.maplibregl || !webgl2() || !window.OMAN_RINGS) return startThree();
      api.mode = "gl";
      var tileErr = 0, tileOk = 0;
      map = new maplibregl.Map({
        container: el, attributionControl: false, preserveDrawingBuffer: true, maxPitch: 72, dragRotate: true,
        center: [56.9, 21.4], zoom: 5, pitch: 50, bearing: -8, maxBounds: MAX_BOUNDS,
        style: { version: 8,
          sources: {
            sat: { type: "raster", tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 18 },
            dem: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 13, encoding: "terrarium" },
            hs: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 13, encoding: "terrarium" },
            mask: { type: "geojson", data: maskGeoJSON(window.OMAN_RINGS) },
            border: { type: "geojson", data: borderGeoJSON(window.OMAN_RINGS) }
          },
          layers: [
            { id: "bg", type: "background", paint: { "background-color": BG } },
            { id: "sat", type: "raster", source: "sat", paint: { "raster-saturation": -0.12, "raster-contrast": 0.08, "raster-brightness-max": 0.94 } },
            { id: "hill", type: "hillshade", source: "hs", paint: { "hillshade-exaggeration": 0.35, "hillshade-shadow-color": BG, "hillshade-highlight-color": "rgba(255,255,255,0.12)" } },
            { id: "mask", type: "fill", source: "mask", paint: { "fill-color": BG, "fill-opacity": 0.84, "fill-antialias": false } },
            { id: "glow-wide", type: "line", source: "border", layout: { "line-join": "round", "line-cap": "round" },
              paint: { "line-color": ACCENT, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 9, 9, 22], "line-blur": ["interpolate", ["linear"], ["zoom"], 4, 8, 9, 18], "line-opacity": 0.32 } },
            { id: "glow-core", type: "line", source: "border", layout: { "line-join": "round", "line-cap": "round" },
              paint: { "line-color": ACCENT, "line-width": 3, "line-blur": 2, "line-opacity": 0.55 } },
            { id: "edge", type: "line", source: "border", layout: { "line-join": "round" },
              paint: { "line-color": "#DDF0FA", "line-width": 1.1, "line-opacity": 0.9 } }
          ],
          terrain: { source: "dem", exaggeration: 1.5 },
          sky: { "sky-color": "#0E1A22", "horizon-color": "#1A2830", "fog-color": BG, "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.7, "fog-ground-blend": 0.35, "atmosphere-blend": 0.5 }
        }
      });
      setAttrib(ATTRIB_GL);
      map.on("error", function (e) { if (e && e.sourceId === "sat") tileErr++; });
      map.on("sourcedata", function (e) { if (e.sourceId === "sat" && e.tile) tileOk++; });
      setTimeout(function () {
        if (api.mode === "gl" && tileOk === 0 && tileErr > 0) { try { map.remove(); } catch (e) { /* ignore */ } map = null; markers = {}; startThree(); }
      }, 9000);
      map.on("load", function () {
        glLoaded = true;
        var h = homeCamera(); map.jumpTo(h); fitZoom = h.zoom;
        map.setMinZoom(Math.max(3, h.zoom - 0.6));
        drawMarkers();
        map.once("idle", function () { window.__mapReady = true; });
      });
      api.resize = function () {
        if (!map) return; map.resize();
        var h = homeCamera(); map.setMinZoom(Math.max(3, h.zoom - 0.6));
      };
      api.overview = function () { if (map) map.flyTo(Object.assign({ duration: 2000, essential: true }, homeCamera())); };
      api.select = function (id, fly) {
        selected = id; syncOn();
        var s = sites.filter(function (q) { return q.id === id; })[0];
        if (!s || !fly || !map) return;
        var mob = isMobile(), p = mob ? { top: 60, bottom: 20, left: 0, right: 0 } : { top: 40, bottom: 170, left: Math.min(400, el.clientWidth * 0.28), right: Math.min(480, el.clientWidth * 0.32) };
        map.flyTo({ center: [s.lon, s.lat], zoom: mob ? 8.2 : 8.7, pitch: 62, bearing: -22, duration: 2400, essential: true, padding: p });
      };
    }
    function pinEl(s) {
      var b = document.createElement("button");
      var pl = s.place || (s.below ? "below" : "above");
      b.type = "button"; b.className = "mk-pin " + pl + (s.id === selected ? " on" : "");
      b.setAttribute("aria-label", s.aria || s.name);
      b.dataset.site = s.id;
      b.innerHTML = pl === "above" ? '<span class="lab">' + s.html + '</span><span class="stem"></span><span class="dot"></span>'
        : '<span class="dot"></span><span class="stem"></span><span class="lab">' + s.html + "</span>";
      b.addEventListener("click", function (e) { e.stopPropagation(); if (opts.onSelect) opts.onSelect(s.id); });
      return b;
    }
    function drawMarkers() {
      if (!map || !glLoaded) return;
      Object.keys(markers).forEach(function (k) { markers[k].remove(); }); markers = {};
      sites.forEach(function (s) {
        var pl = s.place || (s.below ? "below" : "above");
        markers[s.id] = new maplibregl.Marker({ element: pinEl(s), anchor: pl === "below" ? "top" : pl === "side" ? "left" : "bottom" }).setLngLat([s.lon, s.lat]).addTo(map);
      });
    }
    function syncOn() {
      if (api.mode === "gl") Object.keys(markers).forEach(function (k) { markers[k].getElement().classList.toggle("on", k === selected); });
      else if (api.mode === "three" && three) three.select(selected, false);
    }

    // ------------------------------------------------------------------ three.js fallback (extruded Oman outline)
    var three = null;
    function startThree() {
      api.mode = "three";
      el.innerHTML = "";
      setMode("Offline view: satellite map unavailable");
      setAttrib(ATTRIB_3);
      if (!window.THREE || !window.OMAN_RINGS) { el.innerHTML = '<p class="map-none">Map unavailable. Use the site list.</p>'; return; }
      three = threeMap(el, opts);
      three.update(sites, selected);
      api.resize = function () {};
      api.overview = function () { three.overview(); };
      api.select = function (id, fly) { selected = id; three.select(id, fly); };
      window.__mapReady = true;
    }

    api.update = function (list, sel) {
      var same = list.length === sites.length && list.every(function (s, i) { return sites[i].id === s.id && sites[i].html === s.html; });
      sites = list; selected = sel;
      if (api.mode === "gl") { if (same) syncOn(); else drawMarkers(); }
      else if (api.mode === "three" && three) three.update(list, sel);
    };
    api.select = function (id) { selected = id; };
    api.overview = function () {};
    api.resize = function () {};
    try { startGL(); } catch (e) { startThree(); }
    return api;
  };

  // ---------------------------------------------------------------------- three.js scene
  var K = 10, LON0 = 56.6, LAT0 = 20.9, COSL = Math.cos(LAT0 * Math.PI / 180);
  function px(lon) { return (lon - LON0) * COSL * K; }
  function py(lat) { return (lat - LAT0) * K; }
  function ease(t) { return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  function threeMap(el, o) {
    var T = THREE, W = el.clientWidth || 600, H = el.clientHeight || 400;
    var th = { sea: 0x0A0F12, grid: 0x152026, land: 0x2A3A42, landSide: 0x111A1E, coast: 0x8CC8E8, pin: 0xC9D3D8, pinOn: 0x8CC8E8 };
    var renderer = new T.WebGLRenderer({ antialias: true, alpha: false, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(W, H); renderer.setClearColor(th.sea);
    renderer.domElement.className = "om-canvas";
    el.appendChild(renderer.domElement);
    var scene = new T.Scene(); scene.fog = new T.Fog(th.sea, 170, 430);
    var cam = new T.PerspectiveCamera(32, W / H, 1, 2000);
    scene.add(new T.HemisphereLight(0xdfeef4, 0x1a2226, .95));
    var sun = new T.DirectionalLight(0xffffff, .5); sun.position.set(-60, 120, 80); scene.add(sun);
    var gm = new T.LineBasicMaterial({ color: th.grid });
    for (var lon = 50; lon <= 62; lon++) scene.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(px(lon), 0, -py(15)), new T.Vector3(px(lon), 0, -py(28))]), gm));
    for (var lat = 15; lat <= 28; lat++) scene.add(new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(px(50), 0, -py(lat)), new T.Vector3(px(62), 0, -py(lat))]), gm));
    var LAND_H = 1.6;
    window.OMAN_RINGS.forEach(function (r) {
      var s = new T.Shape();
      r.forEach(function (p, i) { var x = px(p[0]), y = py(p[1]); if (i) s.lineTo(x, y); else s.moveTo(x, y); });
      var m = new T.Mesh(new T.ExtrudeGeometry(s, { depth: LAND_H, bevelEnabled: false }), [new T.MeshLambertMaterial({ color: th.land }), new T.MeshLambertMaterial({ color: th.landSide })]);
      m.rotation.x = -Math.PI / 2; scene.add(m);
      var pts = r.map(function (p) { return new T.Vector3(px(p[0]), LAND_H + .02, -py(p[1])); });
      scene.add(new T.LineLoop(new T.BufferGeometry().setFromPoints(pts), new T.LineBasicMaterial({ color: th.coast })));
    });
    var pins = {}, labels = {}, current = null, list = [];
    var group = new T.Group(); scene.add(group);
    function build(sites) {
      Object.keys(labels).forEach(function (k) { labels[k].remove(); });
      while (group.children.length) group.remove(group.children[0]);
      pins = {}; labels = {}; list = sites;
      sites.forEach(function (s) {
        var g = new T.Group(); g.position.set(px(s.lon), LAND_H, -py(s.lat));
        var stem = new T.Mesh(new T.CylinderGeometry(.12, .12, 5, 8), new T.MeshBasicMaterial({ color: th.pin })); stem.position.y = 2.5;
        var head = new T.Mesh(new T.SphereGeometry(.75, 20, 14), new T.MeshLambertMaterial({ color: th.pin, emissive: th.pin, emissiveIntensity: .25 })); head.position.y = 5.2;
        var ring = new T.Mesh(new T.RingGeometry(.9, 1.25, 40), new T.MeshBasicMaterial({ color: th.pinOn, transparent: true, opacity: 0, side: T.DoubleSide }));
        ring.rotation.x = -Math.PI / 2; ring.position.y = .05;
        g.add(stem); g.add(head); g.add(ring); g.userData = { id: s.id, stem: stem, head: head, ring: ring };
        group.add(g); pins[s.id] = g;
        var lb = document.createElement("button");
        lb.type = "button"; lb.className = "om-pin" + (s.below || s.place === "below" || s.place === "side" ? " below" : ""); lb.innerHTML = s.html; lb.dataset.site = s.id;
        lb.setAttribute("aria-label", s.aria || s.name);
        lb.addEventListener("click", function (e) { e.stopPropagation(); if (o.onSelect) o.onSelect(s.id); });
        el.appendChild(lb); labels[s.id] = lb;
      });
    }
    var OVER = { tx: px(56.9), tz: -py(20.6), dist: 165, theta: -.1, phi: .88 };
    var rig = Object.assign({}, OVER), anim = null;
    function place() {
      var sp = Math.sin(rig.phi), cp = Math.cos(rig.phi);
      cam.position.set(rig.tx + rig.dist * sp * Math.sin(rig.theta), rig.dist * cp, rig.tz + rig.dist * sp * Math.cos(rig.theta));
      cam.lookAt(rig.tx, 0, rig.tz);
    }
    function fly(to, ms) { anim = { from: Object.assign({}, rig), to: to, t0: performance.now(), ms: ms || 1300 }; }
    function select(id, animate) {
      current = id;
      list.forEach(function (s) {
        var p = pins[s.id]; if (!p) return; var on = s.id === id, u = p.userData;
        u.head.material.color.set(on ? th.pinOn : th.pin); u.head.material.emissive.set(on ? th.pinOn : th.pin);
        u.stem.material.color.set(on ? th.pinOn : th.pin); p.scale.setScalar(on ? 1.25 : 1);
        labels[s.id].classList.toggle("on", on);
      });
      var s = list.filter(function (q) { return q.id === id; })[0];
      if (s && animate) fly({ tx: px(s.lon), tz: -py(s.lat), dist: 85, theta: rig.theta, phi: Math.min(rig.phi, .95) });
    }
    var drag = null, cvs = renderer.domElement;
    cvs.addEventListener("pointerdown", function (e) { drag = { x: e.clientX, y: e.clientY, th: rig.theta, ph: rig.phi }; anim = null; });
    cvs.addEventListener("pointermove", function (e) { if (!drag) return; rig.theta = drag.th - (e.clientX - drag.x) * .006; rig.phi = Math.max(.15, Math.min(1.25, drag.ph - (e.clientY - drag.y) * .005)); });
    window.addEventListener("pointerup", function () { drag = null; });
    cvs.addEventListener("wheel", function (e) { e.preventDefault(); anim = null; rig.dist = Math.max(40, Math.min(240, rig.dist * (1 + e.deltaY * .001))); }, { passive: false });
    var v = new T.Vector3();
    function frame(now) {
      if (anim) { var k = Math.min(1, (now - anim.t0) / anim.ms), e = ease(k);
        ["tx", "tz", "dist", "theta", "phi"].forEach(function (p) { rig[p] = anim.from[p] + (anim.to[p] - anim.from[p]) * e; });
        if (k >= 1) anim = null; }
      place();
      Object.keys(pins).forEach(function (id) {
        var g = pins[id], u = g.userData, lb = labels[id], below = lb.classList.contains("below");
        if (id === current) { var t = (now / 1600) % 1; u.ring.scale.setScalar(1 + t * 1.6); u.ring.material.opacity = .55 * (1 - t); } else u.ring.material.opacity = 0;
        v.set(g.position.x, below ? g.position.y : g.position.y + 6.6 * g.scale.y, g.position.z).project(cam);
        var sx = (v.x + 1) / 2 * W, sy = (1 - v.y) / 2 * H;
        lb.style.left = sx.toFixed(1) + "px"; lb.style.top = sy.toFixed(1) + "px";
        lb.style.visibility = (v.z > 1 || sx < 20 || sx > W - 20 || sy < 20 || sy > H - 10) ? "hidden" : "";
      });
      renderer.render(scene, cam);
      requestAnimationFrame(frame);
    }
    new ResizeObserver(function () { W = el.clientWidth; H = el.clientHeight; if (!W || !H) return; renderer.setSize(W, H); cam.aspect = W / H; cam.updateProjectionMatrix(); }).observe(el);
    requestAnimationFrame(frame);
    return {
      update: function (sites, sel) {
        var same = sites.length === list.length && sites.every(function (s, i) { return list[i].id === s.id; });
        if (!same) build(sites); else sites.forEach(function (s) { if (labels[s.id]) labels[s.id].innerHTML = s.html; });
        list = sites; select(sel, false);
      },
      select: select,
      overview: function () { fly(Object.assign({}, OVER)); }
    };
  }
})();
