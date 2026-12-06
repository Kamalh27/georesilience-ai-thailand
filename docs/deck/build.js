// Builds the 8-slide AI4SDGs LaunchPad pitch deck: node build.js
// Figures come from docs/RESULTS.md and the prototype database (5 Dec 2026).
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const Lucide = require("lucide-react");
const sharp = require("sharp");
const { applyTheme } = require("./apply_theme.js");

const IMG = path.join(__dirname, "img");
const OUT = path.join(__dirname, "GeoResilienceAI_Thailand_AI4SDGs.pptx");

const THEME = {
  name: "GeoResilience Monsoon",
  headFontFace: "Calibri",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "0F1E2E", lt1: "FFFFFF", dk2: "0B3B5C", lt2: "EDF2F7",
    accent1: "1D4ED8", accent2: "C2410C", accent3: "60A5FA", accent4: "15803D",
    accent5: "B91C1C", accent6: "5B6B7F", hlink: "1D4ED8", folHlink: "6D28D9",
  },
};
const HEX = THEME.colors;
const TODO_DARK = "FDBA74"; // team details still to fill in (on dark)

// ---------------------------------------------------------------- helpers
const iconCache = new Map();
async function icon(name, hex, px = 256) {
  const key = `${name}-${hex}`;
  if (iconCache.has(key)) return iconCache.get(key);
  const Cmp = Lucide[name];
  if (!Cmp) throw new Error(`No lucide icon: ${name}`);
  const svg = renderToStaticMarkup(React.createElement(Cmp, { color: `#${hex}`, size: px, strokeWidth: 2 }));
  const buf = await sharp(Buffer.from(svg)).resize(px, px).png().toBuffer();
  const data = `image/png;base64,${buf.toString("base64")}`;
  iconCache.set(key, data);
  return data;
}

async function crop(file, left, top, width, height) {
  const buf = await sharp(path.join(IMG, file)).extract({ left, top, width, height }).jpeg({ quality: 92 }).toBuffer();
  return `image/jpeg;base64,${buf.toString("base64")}`;
}

const shadow = () => ({ type: "outer", color: HEX.dk1, opacity: 0.14, blur: 8, offset: 2, angle: 90 });

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  pres.title = "GeoResilience-AI Thailand: AI4SDGs LaunchPad pitch";
  pres.subject = "Near-real-time flood impact and risk from Sentinel-1 radar and OlmoEarth";
  pres.author = "GeoResilience-AI team";
  const C = pres.SchemeColor;

  // ---------------------------------------------------------------- layouts
  pres.defineSlideMaster({
    title: "Title dark",
    background: { color: C.text2 },
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.6, w: 6.0, h: 0.3, fontSize: 12, bold: true, color: C.accent3, charSpacing: 1, margin: 0, valign: "top" }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.95, w: 6.0, h: 1.45, fontSize: 40, bold: true, color: C.background1, margin: 0, valign: "top", align: "left" }, text: "" } },
      { placeholder: { options: { name: "subtitle", type: "body", x: 0.6, y: 2.45, w: 6.0, h: 0.85, fontSize: 16, color: C.background2, margin: 0, valign: "top" }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "Content",
    background: { color: C.background1 },
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.35, w: 12.1, h: 0.3, fontSize: 12, bold: true, color: C.accent2, charSpacing: 1, margin: 0, valign: "top" }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.62, w: 12.1, h: 0.75, fontSize: 32, bold: true, color: C.text1, margin: 0, valign: "top", align: "left" }, text: "" } },
      { placeholder: { options: { name: "source", type: "body", x: 0.6, y: 6.7, w: 12.1, h: 0.38, fontSize: 10, color: C.accent6, margin: 0, valign: "top" }, text: "" } },
      { text: { text: "GeoResilience-AI Thailand · AI4SDGs LaunchPad @ AIT · December 2026", options: { x: 0.6, y: 7.12, w: 9, h: 0.25, fontSize: 10, color: C.accent6, margin: 0 } } },
    ],
    slideNumber: { x: 12.2, y: 7.12, w: 0.5, h: 0.25, fontSize: 10, color: C.accent6, align: "right" },
  });

  // small builders bound to this deck
  const txt = (slide, text, opts) => slide.addText(text, { isTextBox: true, margin: 0, valign: "top", ...opts });
  const card = (slide, name, x, y, w, h, fill = C.background2, withShadow = false) =>
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
      x, y, w, h, rectRadius: 0.08, fill: { color: fill }, line: { color: fill, width: 0.5 }, objectName: name,
      ...(withShadow ? { shadow: shadow() } : {}),
    });
  const dot = async (slide, name, iconName, x, y, d, fill = C.accent1, fg = HEX.lt1) => {
    slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill }, objectName: `${name} circle` });
    slide.addImage({ data: await icon(iconName, fg), x: x + d * 0.22, y: y + d * 0.22, w: d * 0.56, h: d * 0.56, objectName: `${name} icon`, altText: name });
  };
  const content = (section, kicker, title, source) => {
    const s = pres.addSlide({ masterName: "Content", sectionTitle: section });
    s.addText(kicker, { placeholder: "kicker" });
    s.addText(title, { placeholder: "title" });
    if (source) s.addText(source, { placeholder: "source" });
    return s;
  };

  // ================================================================ 1. Project and team
  pres.addSection({ title: "Project and team" });
  const s1 = pres.addSlide({ masterName: "Title dark", sectionTitle: "Project and team" });
  s1.addText("AI4SDGS LAUNCHPAD @ AIT · PITCH FOR IMPACT 2026", { placeholder: "kicker" });
  s1.addText("GeoResilience-AI Thailand", { placeholder: "title" });
  s1.addText("Near-real-time flood impact and risk maps from satellite radar and a geospatial foundation model", { placeholder: "subtitle" });

  const chip = (slide, label, x, y, w, filled) => {
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
      x, y, w, h: 0.4, rectRadius: 0.2, objectName: `Chip ${label}`,
      fill: { color: filled ? C.accent2 : C.text2 }, line: { color: filled ? C.accent2 : C.accent3, width: 1 },
    });
    txt(slide, label, { x, y, w, h: 0.4, fontSize: 13, bold: filled, color: C.background1, align: "center", valign: "middle" });
  };
  chip(s1, "Disaster risk reduction", 0.6, 3.45, 2.45, true);
  chip(s1, "Climate adaptation & resilience", 3.2, 3.45, 3.0, false);
  chip(s1, "SDG 11.5", 0.6, 3.97, 1.15, false);
  chip(s1, "SDG 13.1", 1.9, 3.97, 1.15, false);
  chip(s1, "Sendai Framework, Priorities 1 & 4", 3.2, 3.97, 3.0, false);

  txt(s1, "TEAM", { x: 0.6, y: 4.72, w: 6.0, h: 0.3, fontSize: 12, bold: true, color: C.accent3, charSpacing: 1 });
  const member = (y, role) =>
    txt(s1, [
      { text: "[Full name]", options: { bold: true, color: TODO_DARK } },
      { text: `  ${role}  ·  `, options: { color: C.background1 } },
      { text: "[AIT affiliation]", options: { color: TODO_DARK } },
    ], { x: 0.6, y, w: 6.1, h: 0.36, fontSize: 14 });
  member(5.05, "Technical lead: radar & AI");
  member(5.43, "Domain lead: disaster risk");
  member(5.81, "Product lead: app & users");
  txt(s1, [
    { text: "Team contact: ", options: { color: C.background2 } },
    { text: "[name, email]", options: { color: TODO_DARK } },
    { text: "   ·   Qualifying founder (18–35): ", options: { color: C.background2, breakLine: false } },
    { text: "[name, age]", options: { color: TODO_DARK } },
  ], { x: 0.6, y: 6.45, w: 6.1, h: 0.6, fontSize: 12 });

  // hero map: crop of the live app (Chao Phraya, NRT run of 1 Dec 2026), aspect matched to the frame
  const hero = await crop("chaophraya_nrt.jpg", 690, 50, 555, 652);
  s1.addImage({ data: hero, x: 6.95, y: 0, w: 6.383, h: 7.5, objectName: "Hero flood map",
    altText: "Prototype map: new flood water in blue across the Chao Phraya floodplain near Ayutthaya, 1 December 2026" });
  s1.addShape(pres.shapes.RECTANGLE, { x: 6.95, y: 6.85, w: 6.383, h: 0.65, fill: { color: C.text1, transparency: 20 }, line: { color: C.text1, transparency: 20 }, objectName: "Caption backdrop" });
  txt(s1, "Prototype output: new flood water (blue) near Ayutthaya, Sentinel-1 pass of 1 Dec 2026, mapped automatically. Basemap © OpenStreetMap contributors, © CARTO", {
    x: 7.15, y: 6.92, w: 6.0, h: 0.52, fontSize: 10, color: C.background1, valign: "middle" });
  s1.addNotes(
    "GeoResilience-AI Thailand turns every new Sentinel-1 radar pass into a flood map with impact and risk per district, " +
    "for disaster managers. Theme: disaster risk reduction, with climate adaptation as a secondary theme; SDG 11.5 and 13.1. " +
    "The map on the right is real output from our working prototype. Fill in the team names, AIT affiliations, contact and the qualifying founder's age before submitting.");

  // ================================================================ 2. Problem and intended users
  pres.addSection({ title: "Problem and solution" });
  const s2 = content("Problem and solution", "2 · PROBLEM AND INTENDED USERS", "Floods outpace the maps responders need",
    "Sources: rainfall – Royal Irrigation Department via The Star / Asia News Network, 24 Nov 2025; deaths – Al Jazeera, 28 Nov 2025; " +
    "people affected – DDPM data via The Nation. Gaps: team analysis of our prototype runs.");
  const stats = [
    ["630 mm", "of rain in 3 days at Hat Yai, 19–21 Nov 2025; 335 mm on 21 Nov alone"],
    ["145", "deaths across southern Thailand by 28 Nov 2025, 110 of them in Songkhla"],
    ["3.5 M", "people affected across nine southern provinces (DDPM)"],
  ];
  stats.forEach(([big, label], i) => {
    const x = 0.6 + i * 4.1;
    card(s2, `Stat ${big}`, x, 1.55, 3.9, 1.55);
    txt(s2, big, { x: x + 0.3, y: 1.68, w: 3.3, h: 0.75, fontSize: 40, bold: true, color: C.accent1 });
    txt(s2, label, { x: x + 0.3, y: 2.47, w: 3.3, h: 0.55, fontSize: 13, color: C.text1 });
  });

  txt(s2, "Why today's tools fall short", { x: 0.6, y: 3.35, w: 7.2, h: 0.4, fontSize: 18, bold: true, color: C.text1 });
  const gaps = [
    ["CloudRain", "Clouds blind optical satellites", "Monsoon cloud hides floods from optical imagery. Radar sees through it, but needs expert processing."],
    ["Users", "Water extent is not impact", "Responders need the people, buildings, roads and clinics affected in each district, not only a water map."],
    ["Building2", "Flooded cities are easy to miss", "Water between buildings brightens the radar image, so standard water mapping misses towns like Hat Yai."],
  ];
  for (const [i, [ic, head, body]] of gaps.entries()) {
    const y = 3.9 + i * 0.9;
    await dot(s2, head, ic, 0.6, y, 0.6, C.text2);
    txt(s2, head, { x: 1.4, y, w: 6.4, h: 0.3, fontSize: 15, bold: true, color: C.text1 });
    txt(s2, body, { x: 1.4, y: y + 0.32, w: 6.4, h: 0.5, fontSize: 13, color: C.text1 });
  }

  card(s2, "Users card", 8.1, 3.35, 4.6, 3.25);
  txt(s2, "Intended users in Thailand", { x: 8.4, y: 3.5, w: 4.1, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const users = [
    ["ShieldCheck", "DDPM provincial offices", "coordinate rescue, relief and evacuation"],
    ["Landmark", "Local governments", "municipalities and subdistrict offices"],
    ["HandHeart", "Community leaders, volunteers", "warn and check on vulnerable households"],
  ];
  for (const [i, [ic, head, body]] of users.entries()) {
    const y = 3.98 + i * 0.68;
    await dot(s2, head, ic, 8.4, y, 0.48, C.accent1);
    txt(s2, head, { x: 9.05, y: y - 0.02, w: 3.5, h: 0.28, fontSize: 14, bold: true, color: C.text1 });
    txt(s2, body, { x: 9.05, y: y + 0.26, w: 3.5, h: 0.26, fontSize: 12, color: C.accent6 });
  }
  txt(s2, [
    { text: "Study areas: ", options: { bold: true } },
    { text: "Hat Yai (Songkhla), Ayutthaya–Pathum Thani on the Chao Phraya, Mae Sai (Chiang Rai)" },
  ], { x: 8.4, y: 6.0, w: 4.1, h: 0.5, fontSize: 12, color: C.text1 });
  s2.addNotes(
    "The November 2025 Hat Yai flood shows the problem: record rain, more than a hundred deaths in Songkhla, millions affected across the south. " +
    "During monsoon floods optical satellites see only cloud. Radar sees through cloud, but turning it into a useful product takes expertise, " +
    "and a water map alone does not tell a duty officer who is affected. Our own tests also showed that standard radar water mapping misses flooding inside dense towns. " +
    "Our users are DDPM provincial offices, local governments and community leaders.");

  // ================================================================ 3. Solution and essential AI role
  const s3 = content("Problem and solution", "3 · SOLUTION AND ESSENTIAL AI ROLE", "AI turns each radar pass into who is affected",
    "Model: OlmoEarth v1.1 Nano (Allen Institute for AI) with a U-Net head trained by the team. Accuracy: Sen1Floods11 hand-labelled test set, and Bolivia, " +
    "a country held out of training. Radar: Copernicus Sentinel-1 (ESA) via Microsoft Planetary Computer.");
  const steps = [
    ["Satellite", "Sentinel-1 radar", "New pass found every hour; sees through cloud, day and night", false],
    ["BrainCircuit", "OlmoEarth foundation model", "Turns radar into a 128-number summary for every 40 m", true],
    ["Waves", "Flood classifier + physics check", "U-Net maps water at 10 m; radar physics rejects false alarms", true],
    ["Database", "Impact and risk", "People, buildings, roads, clinics per district; 500 m risk grid", false],
    ["BellRing", "Dashboard and alerts", "Maps, district ranking, Thai/English alert drafts to approve", false],
  ];
  for (const [i, [ic, head, body, ai]] of steps.entries()) {
    const x = 0.6 + i * 2.475;
    card(s3, `Step ${i + 1}`, x, 1.55, 2.2, 2.1, ai ? C.text2 : C.background2);
    await dot(s3, head, ic, x + 0.2, 1.73, 0.5, ai ? C.accent3 : C.accent1, ai ? HEX.dk2 : HEX.lt1);
    if (ai) txt(s3, "AI", { x: x + 1.55, y: 1.78, w: 0.45, h: 0.3, fontSize: 12, bold: true, color: C.accent3, align: "right" });
    txt(s3, head, { x: x + 0.2, y: 2.33, w: 1.85, h: 0.5, fontSize: 14, bold: true, color: ai ? C.background1 : C.text1 });
    txt(s3, body, { x: x + 0.2, y: 2.85, w: 1.85, h: 0.72, fontSize: 12, color: ai ? C.background2 : C.text1 });
    if (i < steps.length - 1)
      s3.addShape(pres.shapes.RIGHT_ARROW, { x: x + 2.235, y: 2.475, w: 0.2, h: 0.25, fill: { color: C.accent6 }, line: { color: C.accent6 }, objectName: `Arrow ${i + 1}` });
  }

  txt(s3, "User journey: a DDPM duty officer", { x: 0.6, y: 3.95, w: 5.6, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const journey = [
    "Map ready within about an hour of new radar data",
    "See people, buildings, roads, clinics hit, by district",
    "Rank districts and 500 m cells to send boats and pumps",
    "Approve Thai/English alerts; share via LINE, SMS, radio",
  ];
  journey.forEach((t, i) => {
    const y = 4.45 + i * 0.53;
    s3.addShape(pres.shapes.OVAL, { x: 0.6, y, w: 0.36, h: 0.36, fill: { color: C.accent2 }, line: { color: C.accent2 }, objectName: `Journey ${i + 1}` });
    txt(s3, String(i + 1), { x: 0.6, y, w: 0.36, h: 0.36, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle" });
    txt(s3, t, { x: 1.12, y: y + 0.02, w: 5.1, h: 0.34, fontSize: 14, color: C.text1 });
  });

  const models = ["Threshold on radar (classic)", "OlmoEarth + linear head", "OlmoEarth + U-Net (deployed)"];
  s3.addChart(pres.charts.BAR, [
    { name: "Test set", labels: models, values: [0.311, 0.574, 0.653] },
    { name: "Country held out of training (Bolivia)", labels: models, values: [0.562, 0.693, 0.713] },
  ], {
    x: 6.6, y: 3.9, w: 6.1, h: 2.75, barDir: "col", barGrouping: "clustered", barGapWidthPct: 60,
    chartColors: [HEX.accent1, HEX.accent3],
    showTitle: true, title: "Why AI: match with hand-labelled water (IoU, higher = better)",
    titleFontSize: 13, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00", dataLabelFontSize: 11, dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: HEX.accent6, catAxisLabelFontSize: 11, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 0.85,
    valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showLegend: true, legendPos: "b", legendFontSize: 11, legendFontFace: "+mn-lt", legendColor: HEX.accent6,
    objectName: "IoU chart", altText: "Water IoU: threshold 0.31 test / 0.56 Bolivia; linear head 0.57 / 0.69; U-Net 0.65 / 0.71",
  });
  s3.addNotes(
    "Each new Sentinel-1 pass is picked up automatically. The OlmoEarth foundation model from Ai2 encodes the radar; our U-Net head, trained on Sen1Floods11, " +
    "maps water at 10 m, and a physics check keeps only pixels where backscatter actually dropped on flat ground. PostGIS then computes who and what is affected " +
    "and a risk index. AI is essential: the classic threshold gets an IoU of 0.31 on the test set, our model 0.65, and it holds up (0.71) on a country it never saw.");

  // ================================================================ 4. Prototype and validation
  pres.addSection({ title: "Evidence" });
  const s4 = content("Evidence", "4 · PROTOTYPE AND VALIDATION", "Working prototype, tested on real floods",
    "Data: Copernicus Sentinel-1 via Microsoft Planetary Computer; Overture Maps buildings, roads and places; WorldPop 2025 population; geoBoundaries districts; " +
    "Copernicus DEM; JRC Global Surface Water; ESA WorldCover. Accuracy: Sen1Floods11.");
  const app = await crop("hatyai_impact.jpg", 0, 0, 1300, 640); // excludes dev-tool badge and layer panel
  s4.addImage({ data: app, x: 0.6, y: 1.55, w: 7.45, h: 3.67, objectName: "App screenshot", shadow: shadow(),
    altText: "GeoResilience-AI dashboard showing the Hat Yai flood of 24 November 2025 with impact figures and the flood map" });
  txt(s4, "Live prototype, Hat Yai flood: Sentinel-1 pass of 24 Nov 2025, 06:03 Thai time. Blue = new open water; orange = possible urban flooding (low confidence). Basemap © OpenStreetMap, © CARTO", {
    x: 0.6, y: 5.38, w: 7.45, h: 0.6, fontSize: 12, color: C.accent6 });

  txt(s4, "Results on real data", { x: 8.35, y: 1.5, w: 4.35, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const results = [
    ["0.65 / 0.71", "water IoU: test set / country held out of training"],
    ["25 km² · ~2,200 people", "Hat Yai, Nov 2025: 422 buildings, 45 km of roads; plus 18 km² possible urban flooding"],
    ["225 km² · ~16,900 people", "Chao Phraya, Oct 2024: 21 districts, 9 health facilities, 8 schools"],
    ["5 passes · 1–11 min each", "mapped automatically, 24 Nov–1 Dec 2026; quiet Hat Yai stayed near 1 km²"],
  ];
  results.forEach(([big, label], i) => {
    const y = 1.95 + i * 0.86;
    card(s4, `Result ${i + 1}`, 8.35, y, 4.35, 0.78);
    txt(s4, big, { x: 8.55, y: y + 0.07, w: 4.0, h: 0.32, fontSize: 17, bold: true, color: C.accent1 });
    txt(s4, label, { x: 8.55, y: y + 0.38, w: 4.0, h: 0.38, fontSize: 11, color: C.text1 });
  });
  await dot(s4, "Done", "CircleCheck", 8.35, 5.48, 0.42, C.accent4);
  txt(s4, [{ text: "Done: ", options: { bold: true } }, { text: "end-to-end app on real Sentinel-1 data, from radar to alert" }],
    { x: 8.9, y: 5.46, w: 3.8, h: 0.5, fontSize: 13, color: C.text1 });
  await dot(s4, "Not yet tested", "TriangleAlert", 8.35, 6.05, 0.42, C.accent2);
  txt(s4, [{ text: "Not yet tested: ", options: { bold: true } }, { text: "against Thai reference maps (GISTDA) or with DDPM officers" }],
    { x: 8.9, y: 6.03, w: 3.8, h: 0.5, fontSize: 13, color: C.text1 });
  s4.addNotes(
    "This is the working app, not a mock-up. It runs on real Sentinel-1 data: the Hat Yai flood of November 2025 and the Chao Phraya flood of October 2024, " +
    "and since 5 December it has mapped five new passes automatically. People counts are exposure, not casualties. " +
    "What is not done yet: we have not validated against GISTDA flood maps, and no DDPM officer has used it. Both are our next steps.");

  // ================================================================ 5. Responsible AI and inclusion
  const s5 = content("Evidence", "5 · RESPONSIBLE AI AND INCLUSION", "Decision support, with a human in charge",
    "Screenshot: GeoResilience-AI prototype, Alerts tab, Hat Yai run of 24 Nov 2025. Physics-check figures from the same run. 1784 is the DDPM hotline.");
  const principles = [
    ["UserCheck", "Human oversight", "Decision support only. Alerts stay drafts until a named officer approves them."],
    ["ScanEye", "Explainable maps", "Every flood pixel must pass a radar physics test: 18.7 of 45.1 km² flagged in Hat Yai were rejected."],
    ["LockKeyhole", "Privacy and consent", "Open, aggregate data only. No personal data, phone tracking or household records are collected."],
    ["ShieldCheck", "Data security", "Read-only public map API; approvals logged with name and time. Agency login planned for the pilot."],
    ["Scale", "Bias and limits stated", "Trained on floods outside Thailand; urban flooding is low confidence; 6–12 days between passes."],
    ["Accessibility", "Inclusion", "Thai first, plain words. Alerts name older people, children, patients and people with disabilities."],
  ];
  for (const [i, [ic, head, body]] of principles.entries()) {
    const col = i % 2, row = Math.floor(i / 2);
    const x = 0.6 + col * 3.85, y = 1.55 + row * 1.65;
    card(s5, head, x, y, 3.65, 1.5);
    await dot(s5, head, ic, x + 0.2, y + 0.17, 0.5, C.accent1);
    txt(s5, head, { x: x + 0.85, y: y + 0.27, w: 2.7, h: 0.32, fontSize: 15, bold: true, color: C.text1 });
    txt(s5, body, { x: x + 0.2, y: y + 0.76, w: 3.3, h: 0.7, fontSize: 13, color: C.text1 });
  }
  const alerts = await crop("hatyai_alerts.jpg", 0, 140, 392, 480);
  s5.addImage({ data: alerts, x: 8.8, y: 1.55, w: 3.9, h: 4.78, objectName: "Alerts screenshot", shadow: shadow(),
    altText: "Alerts tab with a Thai flood warning draft for Bang Klam district awaiting officer approval" });
  txt(s5, "Thai alert draft, filled only from the database", {
    x: 8.8, y: 6.38, w: 3.9, h: 0.25, fontSize: 11, color: C.accent6 });
  s5.addNotes(
    "The system supports decisions; it never sends anything on its own. Alerts are templates filled from the database, so the AI cannot invent numbers, " +
    "and a named officer must approve each one. Every map carries its evidence: which pass, which baseline, how much the physics check rejected. " +
    "We use only open, aggregate data. We state our limits openly: the model was trained outside Thailand, and urban flooding is marked low confidence.");

  // ================================================================ 6. Impact and measurement
  const s6 = content("Evidence", "6 · IMPACT AND MEASUREMENT", "Benefits we will measure, not assume",
    "Catalogue check on 5 Dec 2026, Microsoft Planetary Computer: newest Sentinel-1 GRD pass 1 Dec, newest terrain-corrected (RTC) pass 19 Nov. " +
    "Processing times from five automatic runs on a laptop. Reference flood maps: GISTDA.");
  const goals = [
    ["SDG 11.5", "Faster, targeted response to cut flood losses"],
    ["SDG 13.1", "Early warning that builds climate resilience"],
    ["Sendai Priorities 1 & 4", "Understand risk; prepare to respond"],
  ];
  goals.forEach(([head, body], i) => {
    const x = 0.6 + i * 2.87;
    card(s6, head, x, 1.55, 2.67, 0.95);
    txt(s6, head, { x: x + 0.2, y: 1.64, w: 2.35, h: 0.3, fontSize: 14, bold: true, color: C.accent1 });
    txt(s6, body, { x: x + 0.2, y: 1.95, w: 2.35, h: 0.5, fontSize: 12, color: C.text1 });
  });
  const H = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
  const rows = [
    [H("Indicator"), H("Prototype today"), H("Pilot target"), H("How we measure")],
    ["Radar data to impact map", "1–11 min processing", "Under 1 hour", "Run logs"],
    ["Map accuracy vs Thai reference maps", "Not yet measured", "IoU ≥ 0.6 on 3 events", "GISTDA flood maps"],
    ["Districts with impact estimates", "All study districts", "All Songkhla districts", "Impact tables"],
    ["Alerts reviewed within 2 hours", "Workflow built", "80% or more", "Approval log"],
    ["Officers rating it useful", "Not yet tested", "4 of 5 or more", "Pilot survey"],
  ];
  s6.addTable(rows, {
    x: 0.6, y: 2.7, w: 8.4, colW: [2.75, 2.0, 1.85, 1.8], fontSize: 13, color: C.text1, valign: "middle",
    border: { type: "solid", pt: 0.75, color: "CBD5E1" }, margin: [4, 6, 4, 6], rowH: 0.56, autoPage: false, objectName: "Indicators table",
  });

  txt(s6, "Measured in the prototype", { x: 9.3, y: 1.5, w: 3.4, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  card(s6, "Latency stat", 9.3, 1.95, 3.4, 2.25);
  txt(s6, "3.5 days", { x: 9.5, y: 2.05, w: 3.0, h: 0.7, fontSize: 36, bold: true, color: C.accent1 });
  txt(s6, "vs 16 days", { x: 9.5, y: 2.75, w: 3.0, h: 0.35, fontSize: 16, bold: true, color: C.accent6 });
  txt(s6, "age of the newest usable radar pass: our fast path vs waiting for the standard corrected product", {
    x: 9.5, y: 3.15, w: 3.0, h: 0.9, fontSize: 12, color: C.text1 });
  card(s6, "Processing stat", 9.3, 4.35, 3.4, 2.2);
  txt(s6, "1–11 min", { x: 9.5, y: 4.45, w: 3.0, h: 0.7, fontSize: 36, bold: true, color: C.accent1 });
  txt(s6, "per radar pass", { x: 9.5, y: 5.15, w: 3.0, h: 0.35, fontSize: 16, bold: true, color: C.accent6 });
  txt(s6, "processing on a laptop, from flood map to impact and risk, over the 5 automatic runs shown on slide 4", {
    x: 9.5, y: 5.55, w: 3.0, h: 0.9, fontSize: 12, color: C.text1 });
  s6.addNotes(
    "We link the tool to SDG 11.5 and 13.1 and the Sendai Framework. We will judge it on five indicators: speed, accuracy against Thai reference maps, " +
    "coverage of districts, how quickly officers review alerts, and whether officers find it useful. Two things are already measured: our fast radar path " +
    "uses passes 3.5 days old instead of 16, and each pass takes one to eleven minutes to process on a laptop.");

  // ================================================================ 7. Implementation and sustainability
  pres.addSection({ title: "Delivery" });
  const s7 = content("Delivery", "7 · IMPLEMENTATION AND SUSTAINABILITY", "Pilot in Songkhla, then scale across ASEAN",
    "Budget is indicative. Regional timeline (grants and pilots from June 2027) from the UNDP–Tencent call, Oct 2026. " +
    "Partners listed are organisations we plan to approach; there are no agreements yet.");
  const phases = [
    ["Dec 2026", "Validate against GISTDA maps; AIT final pitch 15 Dec; UNDP application by 31 Dec"],
    ["Jan–May 2027", "Approach Songkhla DDPM office; fine-tune on Thai floods; Thai voice alerts"],
    ["Jun–Dec 2027", "Six-month pilot in Songkhla, through the Oct–Dec southern monsoon"],
    ["2028", "More provinces, then areas in Malaysia and Indonesia; add river-gauge data"],
  ];
  s7.addShape(pres.shapes.LINE, { x: 0.75, y: 1.79, w: 11.8, h: 0, line: { color: C.accent6, width: 1.5 }, objectName: "Timeline line" });
  phases.forEach(([when, what], i) => {
    const x = 0.6 + i * 3.05;
    s7.addShape(pres.shapes.OVAL, { x: x + 0.01, y: 1.65, w: 0.28, h: 0.28, fill: { color: i === 0 ? C.accent2 : C.accent1 }, line: { color: C.background1, width: 1.5 }, objectName: `Milestone ${when}` });
    txt(s7, when, { x, y: 2.05, w: 2.85, h: 0.35, fontSize: 15, bold: true, color: i === 0 ? C.accent2 : C.text1 });
    txt(s7, what, { x, y: 2.42, w: 2.85, h: 0.9, fontSize: 13, color: C.text1 });
  });

  card(s7, "Partners", 0.6, 3.65, 3.95, 2.95);
  txt(s7, "Partners to approach", { x: 0.85, y: 3.8, w: 3.5, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const partners = [
    ["DDPM Songkhla office", "pilot users"],
    ["GISTDA", "reference flood maps"],
    ["Hat Yai municipality", "local response"],
    ["AIT", "research, compute, mentors"],
    ["UNDP Youth Moonshot", "pilot grant"],
  ];
  txt(s7, partners.map(([who, why], i) => ({
    text: `${who}: ${why}`, options: { bullet: true, breakLine: i < partners.length - 1 },
  })), { x: 0.85, y: 4.25, w: 3.55, h: 2.2, fontSize: 14, color: C.text1, paraSpaceAfter: 6 });

  s7.addChart(pres.charts.DOUGHNUT, [{
    name: "Budget (USD)",
    labels: ["Cloud compute", "Hosting and storage", "Field validation", "User testing, translation", "Contingency"],
    values: [1500, 600, 1500, 800, 600],
  }], {
    x: 4.75, y: 3.6, w: 4.05, h: 3.05, holeSize: 52,
    chartColors: [HEX.accent1, HEX.dk2, HEX.accent2, HEX.accent4, HEX.accent6],
    showTitle: true, title: "Pilot budget: USD 5,000 for 6 months", titleFontSize: 13, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    showValue: true, showPercent: false, showLabel: false, dataLabelFormatCode: '"$"#,##0', dataLabelColor: HEX.lt1, dataLabelFontSize: 10, dataLabelFontFace: "+mn-lt",
    showLegend: true, legendPos: "r", legendFontSize: 10, legendFontFace: "+mn-lt", legendColor: HEX.dk1,
    objectName: "Budget chart", altText: "Budget: compute 1,500; hosting 600; field validation 1,500; user testing and translation 800; contingency 600 USD",
  });

  card(s7, "Sustainability", 9.0, 3.65, 3.7, 2.95);
  txt(s7, "Running and scaling", { x: 9.25, y: 3.8, w: 3.3, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const sustain = [
    ["Globe", "Free, open data: Copernicus, Overture, WorldPop"],
    ["Cpu", "Model runs on a CPU or laptop GPU; one small server"],
    ["MapPinned", "New area = settings and a data load, no new code"],
    ["Code", "Open-source release planned for agencies"],
  ];
  for (const [i, [ic, t]] of sustain.entries()) {
    const y = 4.28 + i * 0.57;
    await dot(s7, t, ic, 9.25, y, 0.4, C.accent1);
    txt(s7, t, { x: 9.8, y: y - 0.04, w: 2.8, h: 0.5, fontSize: 12, color: C.text1, valign: "middle" });
  }
  s7.addNotes(
    "Next: validate this month, then use January to May to approach the Songkhla DDPM office and fine-tune on Thai floods. " +
    "The pilot runs from June to December 2027 so it covers the southern monsoon, which peaks from October to December. " +
    "The budget is about 5,000 US dollars, the size of a UNDP Pilot Award. Running costs stay low: free satellite and map data, and a model that runs on a CPU. " +
    "Adding a new province is configuration, which is how we would scale to Malaysia and Indonesia.");

  // ================================================================ 8. Team readiness and next steps
  const s8 = content("Delivery", "8 · TEAM READINESS AND NEXT STEPS", "Ready to pilot: our team and what we need",
    "References: Copernicus Sentinel-1 (ESA) via Microsoft Planetary Computer · OlmoEarth (Allen Institute for AI) · Sen1Floods11 (Bonafilia et al., 2020) · " +
    "Copernicus DEM GLO-30 · JRC Global Surface Water (Pekel et al., 2016) · ESA WorldCover 2021 · WorldPop 2025 · Overture Maps (Nov 2026) · geoBoundaries · " +
    "basemaps © OpenStreetMap contributors, © CARTO");

  card(s8, "Team", 0.6, 1.55, 4.0, 5.0);
  txt(s8, "Team and responsibilities", { x: 0.85, y: 1.7, w: 3.5, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const roles = [
    ["Technical lead", "Radar processing, AI model, data pipeline, app back end"],
    ["Domain and partnerships lead", "Disaster risk, DDPM and GISTDA liaison, validation"],
    ["Product lead", "Web app, user testing with officers, pitch"],
  ];
  roles.forEach(([role, duty], i) => {
    const y = 2.2 + i * 1.1;
    txt(s8, [{ text: "[Full name]", options: { color: C.accent2, bold: true } }, { text: `  ${role}`, options: { bold: true } }],
      { x: 0.85, y, w: 3.55, h: 0.32, fontSize: 14, color: C.text1 });
    txt(s8, duty, { x: 0.85, y: y + 0.34, w: 3.55, h: 0.55, fontSize: 13, color: C.text1 });
  });
  txt(s8, [{ text: "Availability: ", options: { bold: true } }, { text: "[confirm which founder joins the UNDP online programme from March 2027]", options: { color: C.accent2 } }],
    { x: 0.85, y: 5.55, w: 3.55, h: 0.8, fontSize: 12, color: C.text1 });

  txt(s8, "Next 30 days", { x: 4.9, y: 1.55, w: 3.8, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const next = [
    ["9–14 Dec", "Check Hat Yai and Chao Phraya maps against GISTDA flood maps"],
    ["15 Dec", "Final pitch at AIT with a live demo"],
    ["By 31 Dec", "UNDP regional application and a 2-minute demo video"],
    ["Jan 2027", "First meeting with the Songkhla DDPM office"],
  ];
  next.forEach(([when, what], i) => {
    const y = 2.05 + i * 1.08;
    card(s8, `Milestone ${when}`, 4.9, y, 3.8, 0.95, C.background2);
    txt(s8, when, { x: 5.1, y: y + 0.1, w: 3.4, h: 0.3, fontSize: 14, bold: true, color: C.accent2 });
    txt(s8, what, { x: 5.1, y: y + 0.42, w: 3.45, h: 0.5, fontSize: 13, color: C.text1 });
  });

  txt(s8, "Support we need", { x: 9.0, y: 1.55, w: 3.7, h: 0.35, fontSize: 16, bold: true, color: C.text1 });
  const needs = [
    ["Cpu", "Compute credits", "GPU time to fine-tune on Thai floods"],
    ["Database", "Data access", "GISTDA flood archives, DDPM incident reports"],
    ["Handshake", "Introductions", "Songkhla DDPM and local government"],
    ["GraduationCap", "Mentoring", "Public-sector deployment, sustainability"],
  ];
  for (const [i, [ic, head, body]] of needs.entries()) {
    const y = 2.05 + i * 1.08;
    await dot(s8, head, ic, 9.0, y + 0.1, 0.55, C.text2);
    txt(s8, head, { x: 9.7, y: y + 0.08, w: 3.0, h: 0.32, fontSize: 15, bold: true, color: C.text1 });
    txt(s8, body, { x: 9.7, y: y + 0.42, w: 3.0, h: 0.5, fontSize: 13, color: C.text1 });
  }
  s8.addNotes(
    "We have the technical core built. Over the next month we validate against GISTDA, pitch on 15 December, and submit the UNDP application with a demo video. " +
    "To pilot we need GPU credits, access to GISTDA and DDPM data, an introduction to the Songkhla DDPM office, and mentoring on public-sector deployment. " +
    "Fill in team names and confirm programme availability before submitting.");

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch((e) => { console.error(e); process.exit(1); });
