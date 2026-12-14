// Hand-drawn landscape for the Today hero: layered ridges, a trail and a sun or
// moon, coloured by time of day. Returns an SVG string sized to cover its box.
(function () {
  const PALETTES = {
    dawn: { sky: ["#5E6B9E", "#C99AA8", "#F2C3A3", "#F8DCC4"], sun: "#FFE9CF", ridges: ["#B597B0", "#8F7EA6", "#6E6A95", "#4C5580", "#2F3A5E"], trail: "#F8E3CF", mist: "rgba(255,236,220,.55)", stars: 0 },
    day: { sky: ["#5D8FC4", "#8DB6DB", "#BFD7EA", "#E4EEF2"], sun: "#FFF8E8", ridges: ["#9DB7C9", "#7E9DB2", "#5F8597", "#4A6F78", "#34555C"], trail: "#EFE6D6", mist: "rgba(240,246,250,.6)", stars: 0 },
    dusk: { sky: ["#2F3463", "#7B5C8E", "#D98A8A", "#F3B488"], sun: "#FFD9B0", ridges: ["#A0708C", "#7A5A80", "#573F6B", "#3B2E55", "#251E3D"], trail: "#F4C9A9", mist: "rgba(255,210,190,.4)", stars: 0.3 },
    night: { sky: ["#0E1430", "#1D2550", "#34406E", "#4E5A86"], sun: "#F3F1E6", ridges: ["#3E4A78", "#303B66", "#232D54", "#182042", "#0F1531"], trail: "#AEB6D8", mist: "rgba(160,170,220,.25)", stars: 1 }
  };
  function pick(h) { return h >= 5 && h < 10 ? "dawn" : h >= 10 && h < 17 ? "day" : h >= 17 && h < 21 ? "dusk" : "night"; }
  const RIDGES = [
    "M0 470 C 90 420 160 440 230 400 S 360 330 430 370 S 560 420 640 380 L 640 900 L 0 900 Z",
    "M0 540 C 70 500 150 470 220 500 S 330 560 410 500 S 540 430 640 470 L 640 900 L 0 900 Z",
    "M0 610 C 110 560 190 600 280 570 S 430 520 520 570 S 600 600 640 590 L 640 900 L 0 900 Z",
    "M0 690 C 120 650 230 680 320 660 S 500 630 640 670 L 640 900 L 0 900 Z",
    "M0 780 C 140 740 260 770 380 750 S 560 730 640 760 L 640 900 L 0 900 Z"
  ];
  window.cirqaScene = function (hour) {
    const k = pick(hour == null ? new Date().getHours() : hour), P = PALETTES[k];
    const sunY = k === "dawn" ? 380 : k === "day" ? 170 : k === "dusk" ? 400 : 150;
    let stars = "";
    if (P.stars) {
      let s = 7;
      const rnd = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
      for (let i = 0; i < 70; i++) stars += `<circle cx="${(rnd() * 640).toFixed(0)}" cy="${(rnd() * 380).toFixed(0)}" r="${(rnd() * 1.4 + 0.3).toFixed(1)}" fill="#fff" opacity="${(P.stars * (0.3 + rnd() * 0.7)).toFixed(2)}"/>`;
    }
    return `<svg viewBox="0 0 640 900" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">${P.sky.map((c, i) => `<stop offset="${(i / (P.sky.length - 1)) * 0.62}" stop-color="${c}"/>`).join("")}</linearGradient>
        <radialGradient id="sun" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="${P.sun}" stop-opacity=".95"/><stop offset=".25" stop-color="${P.sun}" stop-opacity=".5"/><stop offset="1" stop-color="${P.sun}" stop-opacity="0"/></radialGradient>
        <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${P.mist}" stop-opacity="0"/><stop offset=".5" stop-color="${P.mist}"/><stop offset="1" stop-color="${P.mist}" stop-opacity="0"/></linearGradient>
      </defs>
      <rect width="640" height="900" fill="url(#sky)"/>
      ${stars}
      <circle cx="440" cy="${sunY}" r="210" fill="url(#sun)"/>
      <circle cx="440" cy="${sunY}" r="${k === "night" ? 26 : 34}" fill="${P.sun}" opacity="${k === "day" ? 0.9 : 0.85}"/>
      ${RIDGES.map((d, i) => `<path d="${d}" fill="${P.ridges[i]}"/>${i === 1 || i === 2 ? `<rect y="${470 + i * 70}" width="640" height="90" fill="url(#mist)"/>` : ""}`).join("")}
      <path d="M150 900 C 230 840 300 820 330 780 S 300 720 350 690 S 420 650 400 620" fill="none" stroke="${P.trail}" stroke-width="3" stroke-linecap="round" stroke-dasharray="1 9" opacity=".8"/>
    </svg>`;
  };
})();
