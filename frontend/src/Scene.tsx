import { memo, useEffect, useRef, useState } from "react";
import "./scene.css";

// Scenes that share the painted sky below, in the order of its weights.
const skies = [
  { id: "day", name: "Ban ngày", light: true },
  { id: "night", name: "Ban đêm", light: false },
  { id: "aurora", name: "Cực quang tối", light: false },
  { id: "dawn", name: "Cực quang sáng", light: true },
] as const;
export const scenes = [
  { id: "paper", name: "Tối giản", light: true },
  { id: "blast", name: "Bùng nổ", light: false },
  ...skies,
] as const;
export type SceneId = (typeof scenes)[number]["id"];

export function savedScene(): SceneId {
  try {
    const value = localStorage.getItem("lms.scene");
    return scenes.find((s) => s.id === value)?.id ?? "day";
  } catch {
    return "day";
  }
}

export function ScenePicker({
  value,
  change,
}: {
  value: SceneId;
  change: (scene: SceneId) => void;
}) {
  return (
    <div className="scenePicker" role="group" aria-label="Giao diện">
      {scenes.map((s) => (
        <button
          key={s.id}
          type="button"
          className={"thumb " + s.id}
          aria-pressed={value === s.id}
          aria-label={"Giao diện " + s.name.toLowerCase()}
          title={s.name}
          onClick={() => change(s.id)}
        >
          <span>{s.name}</span>
        </button>
      ))}
    </div>
  );
}

const vertex = `attribute vec2 a; void main() { gl_Position = vec4(a, 0., 1.); }`;
// One sky per scene. The weights cross-fade when the scene changes.
const fragment = `
precision highp float;
uniform vec2 size;
uniform float time;
uniform vec4 mixing;
uniform vec2 look;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x),
             mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
  float v = 0., a = .5;
  for (int i = 0; i < 5; i++) {
    v += a * noise(p);
    p = mat2(1.6, 1.2, -1.2, 1.6) * p + 7.1;
    a *= .5;
  }
  return v;
}
float stars(vec2 p, float scale, float amount) {
  vec2 cell = floor(p * scale), f = fract(p * scale) - .5;
  float h = hash(cell);
  vec2 shift = vec2(hash(cell + 3.7), hash(cell + 9.2)) - .5;
  float glow = smoothstep(.09, .0, length(f - shift * .7));
  return step(1. - amount, h) * glow * (.55 + .45 * sin(time * (.6 + h) + h * 60.));
}

vec3 day(vec2 p, float w) {
  vec2 sun = vec2(w * .85, w < 1. ? .885 : .75);
  vec3 c = mix(vec3(1., .87, .70), vec3(.74, .87, .95), smoothstep(.14, .56, p.y));
  c = mix(c, vec3(.42, .67, .88), smoothstep(.45, 1.05, p.y));
  float d = distance(p, sun);
  c += vec3(1., .62, .28) * .30 * exp(-d * 4.6);
  vec2 q = vec2(p.x * 1.25 - time * .012, p.y * 3.1);
  float shape = fbm(q + fbm(q * 1.4 + time * .01) * .7);
  float cloud = smoothstep(.47, .80, shape) * smoothstep(.24, .5, p.y);
  float shade = fbm(q + vec2(.16, -.22));
  vec3 lit = mix(vec3(1., .985, .965), vec3(.80, .86, .92), smoothstep(.42, .76, shade));
  lit += vec3(.12, .05, .0) * exp(-d * 3.);
  c = mix(c, lit, cloud * .92);
  vec2 v = p - sun;
  float angle = atan(v.y, v.x);
  float ray = noise(vec2(angle * 9., time * .06)) * noise(vec2(angle * 23. + 4., time * .09));
  c += vec3(1., .82, .55) * ray * .34 * exp(-d * 1.5) * smoothstep(.02, .2, d);
  float r = w < 1. ? .032 : .046;
  c = mix(c, vec3(1., .97, .86), smoothstep(r + .012, r, d));
  c += vec3(1., .78, .42) * .35 * exp(-max(d - r, 0.) * 14.);
  return min(c, 1.);
}
vec3 night(vec2 p, float w) {
  vec2 moon = vec2(w * .82, w < 1. ? .885 : .76);
  vec3 c = mix(vec3(.17, .29, .43), vec3(.035, .078, .155), smoothstep(.12, .62, p.y));
  c = mix(c, vec3(.012, .028, .068), smoothstep(.5, 1.05, p.y));
  float band = exp(-pow((p.y - .38 - p.x * .3) * 4.2, 2.));
  c += vec3(.10, .13, .21) * band * fbm(p * 5.) * 1.3;
  float s = stars(p, 34., .13) + stars(p + 4., 68., .10) * .6 + stars(p + 9., 120., .1 + band * .3) * .5;
  c += vec3(.86, .93, 1.) * s * smoothstep(.2, .6, p.y);
  vec2 v = p - moon;
  float d = length(v), r = w < 1. ? .036 : .06;
  c += vec3(.42, .58, .80) * (.42 * exp(-d * 5.5) + .22 * exp(-d * 1.7));
  float sea = smoothstep(.42, .68, fbm(v * 26. + 3.));
  vec3 disk = mix(vec3(.99, .97, .90), vec3(.74, .76, .78), sea * .6);
  c = mix(c, disk, smoothstep(r, r - .004, d));
  vec2 q = vec2(p.x * 1.1 - time * .014, p.y * 3.8);
  float cloud = smoothstep(.46, .86, fbm(q + fbm(q * 1.3) * .8)) * smoothstep(.95, .3, p.y);
  c = mix(c, vec3(.10, .17, .27) + vec3(.40, .50, .62) * exp(-d * 2.8), cloud * .72);
  return c;
}
// Curtains hang from a folded line and fade upward.
vec4 curtain(vec2 p, float seed, float base) {
  float fold = fbm(vec2(p.x * 1.15 + seed, time * .035 + seed)) - .5;
  float line = base + fold * .62;
  float h = p.y - line;
  float pleat = noise(vec2((p.x + fold * 1.4) * 17. + seed, time * .16));
  float fine = noise(vec2((p.x + fold * 1.4) * 62. + seed, time * .3));
  float beam = pow(pleat, 1.4) * (.55 + .7 * fine);
  float body = smoothstep(-.025, .03, h) * exp(-max(h, 0.) * (3.2 + 2.6 * pleat));
  return vec4(h, beam * body, body, pleat);
}
vec3 aurora(vec2 p, float w) {
  vec3 c = mix(vec3(.075, .085, .20), vec3(.022, .028, .075), smoothstep(.0, .7, p.y));
  c += vec3(.8, .87, 1.) * (stars(p, 38., .2) + stars(p + 7., 90., .15) * .5);
  for (int i = 0; i < 3; i++) {
    float n = float(i);
    vec4 k = curtain(p + vec2(n * .37, 0.), n * 5.3, .34 + n * .15);
    vec3 tint = mix(vec3(.20, .92, .80), vec3(.36, .42, 1.), smoothstep(.0, .22, k.x));
    tint = mix(tint, vec3(.86, .36, .95), smoothstep(.16, .5, k.x));
    c += tint * k.y * (.82 - n * .17) + tint * k.z * .07;
  }
  return c;
}
vec3 dawn(vec2 p, float w) {
  vec3 c = mix(vec3(1., .955, .965), vec3(.90, .935, 1.), smoothstep(.0, .9, p.y));
  for (int i = 0; i < 3; i++) {
    float n = float(i);
    vec4 k = curtain(p + vec2(n * .41 + .2, 0.), n * 4.1 + 2., .22 + n * .2);
    vec3 tint = mix(vec3(.38, .80, .86), vec3(.50, .55, .98), smoothstep(.0, .2, k.x));
    tint = mix(tint, vec3(.93, .58, .88), smoothstep(.14, .46, k.x));
    c = mix(c, tint, min(.5, k.y * .62 + k.z * .13));
  }
  return c;
}
void main() {
  vec2 p = gl_FragCoord.xy / size.y + look * .012;
  float w = size.x / size.y;
  vec3 c = vec3(0.);
  if (mixing.x > .001) c += mixing.x * day(p, w);
  if (mixing.y > .001) c += mixing.y * night(p, w);
  if (mixing.z > .001) c += mixing.z * aurora(p, w);
  if (mixing.w > .001) c += mixing.w * dawn(p, w);
  c += (hash(gl_FragCoord.xy + fract(time)) - .5) / 90.;
  gl_FragColor = vec4(c, 1.);
}`;

function start(gl: WebGLRenderingContext) {
  const program = gl.createProgram()!;
  for (const [type, source] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([-1, -1, 3, -1, -1, 3]),
    gl.STATIC_DRAW,
  );
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "a");
  gl.vertexAttribPointer(
    gl.getAttribLocation(program, "a"),
    2,
    gl.FLOAT,
    false,
    0,
    0,
  );
  const at = (name: string) => gl.getUniformLocation(program, name);
  return {
    size: at("size"),
    time: at("time"),
    mixing: at("mixing"),
    look: at("look"),
  };
}

function random(seed: number) {
  return () => (seed = (seed * 16807) % 2147483647) / 2147483647;
}
// Overlapping circles read as a canopy once they share one fill.
function canopy(seed: number, count: number, y: number, size: number) {
  const next = random(seed);
  let path = "";
  for (let i = 0; i < count; i++) {
    const r = size * (0.55 + next() * 0.75);
    const x = (i / (count - 1)) * 1720 - 60 + (next() - 0.5) * size;
    const cy = y - next() * size * 0.7;
    path += `M${(x - r).toFixed(1)} ${cy.toFixed(1)}a${r.toFixed(1)} ${r.toFixed(1)} 0 1 0 ${(2 * r).toFixed(1)} 0a${r.toFixed(1)} ${r.toFixed(1)} 0 1 0 ${(-2 * r).toFixed(1)} 0`;
  }
  return path;
}
function tree(x: number, ground: number, scale: number, seed: number) {
  const next = random(seed);
  const leaves: [number, number, number][] = [];
  for (let i = 0; i < 26; i++) {
    const a = next() * Math.PI * 2,
      d = Math.sqrt(next());
    leaves.push([
      x + Math.cos(a) * d * 96 * scale,
      ground - 150 * scale + Math.sin(a) * d * 38 * scale,
      (15 + next() * 19) * scale,
    ]);
  }
  return { x, ground, scale, leaves };
}
const far = canopy(77, 58, 214, 26);
const middle = canopy(4021, 46, 262, 28);
const trees = [
  tree(505, 318, 1.12, 91),
  tree(1395, 322, 1.3, 5077),
  tree(60, 326, 1.4, 640),
];
const windows = Array.from({ length: 3 * 18 }, (_, i) => ({
  x: 700 + (i % 18) * 30 + (i % 18 > 8 ? 70 : 0),
  y: 158 + Math.floor(i / 18) * 34,
  lit: [2, 3, 7, 12, 16, 20, 21, 25, 29, 33, 38, 39, 44, 50].includes(i),
}));

const Land = memo(function Land() {
  return (
    <svg
      className="land"
      viewBox="0 0 1600 340"
      preserveAspectRatio="xMidYMax slice"
      aria-hidden="true"
    >
      <g className="farLand">
        <path d={far} />
        <rect x="-60" y="212" width="1720" height="140" />
      </g>
      <g className="school">
        <path
          className="roof"
          d="M684 146 700 126H956V146zM1024 146V126H1290L1306 146z"
        />
        <rect className="wall" x="692" y="146" width="606" height="130" />
        <rect className="hall" x="950" y="108" width="80" height="168" />
        <path className="roof" d="M940 110 990 78 1040 110z" />
        <circle className="clock" cx="990" cy="128" r="10" />
        <path className="hands" d="M990 128V121M990 128H995" />
        {[180, 214, 248].map((y) => (
          <path key={y} className="rail" d={`M692 ${y}H950M1030 ${y}H1298`} />
        ))}
        {windows.map((w, i) => (
          <rect
            key={i}
            className={w.lit ? "window lit" : "window"}
            x={w.x}
            y={w.y}
            width="16"
            height="17"
          />
        ))}
        <path className="door" d="M974 276V238a16 16 0 0 1 32 0V276z" />
      </g>
      <g className="middleLand">
        <path d={middle} />
        <rect x="-60" y="260" width="1720" height="100" />
      </g>
      <g className="flag">
        <path className="pole" d="M850 300V96" />
        <path
          className="cloth"
          d="M851 98Q866 92 881 98T911 98V118Q896 124 881 118T851 118z"
        >
          <animate
            attributeName="d"
            dur="3.6s"
            repeatCount="indefinite"
            values="M851 98Q866 92 881 98T911 98V118Q896 124 881 118T851 118z;M851 98Q866 104 881 98T909 96V116Q896 112 881 118T851 118z;M851 98Q866 92 881 98T911 98V118Q896 124 881 118T851 118z"
          />
        </path>
        <path
          className="star"
          d="m880 102 1.6 4.3 4.6.2-3.6 2.8 1.3 4.4-3.9-2.6-3.8 2.6 1.2-4.4-3.6-2.8 4.6-.2z"
        />
      </g>
      <g className="nearLand">
        {trees.map((t) => (
          <g key={t.x}>
            <path
              d={`M${t.x - 7 * t.scale} ${t.ground + 20}Q${t.x - 2} ${t.ground - 60 * t.scale} ${t.x - 34 * t.scale} ${t.ground - 128 * t.scale}L${t.x} ${t.ground - 84 * t.scale}L${t.x + 40 * t.scale} ${t.ground - 134 * t.scale}Q${t.x + 6} ${t.ground - 58 * t.scale} ${t.x + 9 * t.scale} ${t.ground + 20}z`}
            />
            {t.leaves.map(([x, y, r], i) => (
              <circle key={i} cx={x} cy={y} r={r} />
            ))}
            {t.leaves.slice(0, 17).map(([x, y, r], i) => (
              <ellipse
                key={"b" + i}
                className="blossom"
                cx={x + r * 0.2}
                cy={y - r * 0.45}
                rx={r * 0.62}
                ry={r * 0.3}
              />
            ))}
          </g>
        ))}
        <path d="M-60 312Q400 292 800 304T1660 298V360H-60z" />
      </g>
    </svg>
  );
});

// The sky and schoolyard behind the chat. It holds still while people read.
export const Scene = memo(function Scene({
  scene,
  calm,
}: {
  scene: SceneId;
  calm: boolean;
}) {
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const target = useRef({ scene, calm });
  const wake = useRef(() => {});
  const [flat, setFlat] = useState(false);
  target.current = { scene, calm };
  useEffect(() => wake.current(), [scene, calm]);
  useEffect(() => {
    const el = canvas.current!;
    const gl = el.getContext("webgl", {
      antialias: false,
      alpha: false,
      powerPreference: "low-power",
    });
    const uniforms = gl && start(gl);
    if (!gl || !uniforms) {
      setFlat(true);
      return;
    }
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    const weights: number[] = skies.map((s) =>
      s.id === target.current.scene ? 1 : 0,
    );
    let frame = 0,
      previous = 0,
      clock = 40,
      slow = 0,
      frozen = false;
    const look = [0, 0],
      aim = [0, 0];
    function resize() {
      const ratio = Math.min(1, 1100 / innerWidth);
      el.width = Math.max(1, Math.round(el.clientWidth * ratio));
      el.height = Math.max(1, Math.round(el.clientHeight * ratio));
      gl!.viewport(0, 0, el.width, el.height);
      wake.current();
    }
    function draw(now: number) {
      frame = 0;
      const gap = previous ? now - previous : 33;
      if (gap < 30) {
        frame = requestAnimationFrame(draw);
        return;
      }
      previous = now;
      // Weak graphics hardware gets a still sky instead of a stuttering page.
      if (gap > 110 && gap < 2000) slow++;
      else slow = Math.max(0, slow - 0.2);
      if (slow > 8) frozen = true;
      const seconds = Math.min(gap, 60) / 1000;
      const quiet = still.matches || frozen;
      if (!quiet) clock += seconds;
      let settled = true;
      skies.forEach((s, i) => {
        const goal = s.id === target.current.scene ? 1 : 0;
        const step = quiet ? 1 : seconds / 0.9;
        weights[i] += Math.max(-step, Math.min(step, goal - weights[i]));
        if (weights[i] !== goal) settled = false;
      });
      look.forEach((value, i) => (look[i] += (aim[i] - value) * 0.07));
      if (!quiet) {
        root.current?.style.setProperty("--lookX", look[0].toFixed(4));
        root.current?.style.setProperty("--lookY", look[1].toFixed(4));
      }
      gl!.uniform2f(uniforms!.size, el.width, el.height);
      gl!.uniform1f(uniforms!.time, clock);
      gl!.uniform4f(
        uniforms!.mixing,
        weights[0],
        weights[1],
        weights[2],
        weights[3],
      );
      gl!.uniform2f(uniforms!.look, look[0], look[1]);
      gl!.drawArrays(gl!.TRIANGLES, 0, 3);
      if (!document.hidden && (!settled || (!quiet && !target.current.calm)))
        frame = requestAnimationFrame(draw);
    }
    wake.current = () => {
      if (frame) return;
      previous = 0;
      frame = requestAnimationFrame(draw);
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      aim[0] = (e.clientX / innerWidth) * 2 - 1;
      aim[1] = 1 - (e.clientY / innerHeight) * 2;
    };
    const lost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(frame);
      wake.current = () => {};
      setFlat(true);
    };
    const visible = () => wake.current();
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    addEventListener("pointermove", move);
    el.addEventListener("webglcontextlost", lost);
    document.addEventListener("visibilitychange", visible);
    still.addEventListener("change", visible);
    return () => {
      wake.current = () => {};
      cancelAnimationFrame(frame);
      observer.disconnect();
      removeEventListener("pointermove", move);
      el.removeEventListener("webglcontextlost", lost);
      document.removeEventListener("visibilitychange", visible);
      still.removeEventListener("change", visible);
    };
  }, []);
  return (
    <div
      ref={root}
      className={"scene" + (calm ? " calm" : "") + (flat ? " flat" : "")}
      aria-hidden="true"
    >
      <canvas ref={canvas} />
      <Land />
      <div className="sceneVeil" />
    </div>
  );
});

// Project a moving family of curved filaments onto a softly illuminated sphere.
export const Halo = memo(function Halo() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      previous = -50;
    const size = 320;
    el.width = el.height = size * 2;
    ctx.scale(size / 100, size / 100);
    ctx.translate(100, 100);
    const gradient = ctx.createLinearGradient(-65, -26, 65, 26);
    ["#61fbff", "#3b8aff", "#8f72ff", "#ff89ef"].forEach((c, i) =>
      gradient.addColorStop(i / 3, c),
    );
    const glow = ctx.createRadialGradient(0, 0, 12, 0, 0, 100);
    glow.addColorStop(0, "#6577ff35");
    glow.addColorStop(0.6, "#5141ff42");
    glow.addColorStop(1, "#536eff00");
    function draw(now: number) {
      cancelAnimationFrame(frame);
      if (!motion.matches && !document.hidden)
        frame = requestAnimationFrame(draw);
      if (!motion.matches && now - previous < 33) return;
      previous = now;
      const t = motion.matches ? 0 : now * 0.00065;
      const c = ctx!;
      c.clearRect(-100, -100, 200, 200);
      c.fillStyle = glow;
      c.fillRect(-100, -100, 200, 200);
      c.strokeStyle = gradient;
      c.globalCompositeOperation = "lighter";
      const count = 46;
      for (let i = 0; i < count; i++) {
        const f = i / count,
          m = f * 2 * Math.PI;
        c.globalAlpha = 0.23 + 0.22 * Math.cos(m + t) ** 2;
        c.lineWidth = 0.62;
        c.beginPath();
        for (let j = 0; j <= 128; j++) {
          const a = (j * Math.PI) / 64;
          const radius =
            53 +
            9 * Math.sin(3 * a + t + m) +
            5 * Math.cos(2 * a - 1.2 * t + m) +
            4 * Math.sin(a * 4 + t * 1.4 - m);
          const x = radius * Math.cos(a),
            y = radius * Math.sin(a);
          c.lineTo(x, y + 7 * Math.sin(2 * a + m - t));
        }
        c.closePath();
        c.stroke();
      }
      c.globalAlpha = 1;
      c.globalCompositeOperation = "source-over";
    }
    const restart = () => {
      previous = -50;
      draw(performance.now());
    };
    restart();
    motion.addEventListener("change", restart);
    document.addEventListener("visibilitychange", restart);
    return () => {
      cancelAnimationFrame(frame);
      motion.removeEventListener("change", restart);
      document.removeEventListener("visibilitychange", restart);
    };
  }, []);
  return <canvas className="halo" ref={canvas} aria-hidden="true" />;
});
