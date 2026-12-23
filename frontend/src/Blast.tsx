import { memo, useEffect, useRef, useState } from "react";

const triangle = `attribute vec2 a; void main() { gl_Position = vec4(a, 0., 1.); }`;
// A cloud of colored powder thrown out from one point, lit from its center.
const cloud = `
precision highp float;
uniform vec2 size, origin;
uniform float age, drift, dim, pulse;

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
vec3 powder(float h) {
  h = fract(h) * 5.;
  vec3 a = vec3(1., .77, .04), b = vec3(1., .30, .06), c = vec3(.98, .05, .36),
       d = vec3(.30, .13, .95), e = vec3(.0, .66, .88);
  vec3 r = mix(a, b, smoothstep(.2, .8, h));
  r = mix(r, c, smoothstep(1.2, 1.8, h));
  r = mix(r, d, smoothstep(2.2, 2.8, h));
  r = mix(r, e, smoothstep(3.2, 3.8, h));
  return mix(r, a, smoothstep(4.5, 5., h));
}
void main() {
  vec2 p = (gl_FragCoord.xy - origin * size) / size.y;
  p.x *= .82;
  float r = length(p) + 1e-4;
  vec2 d = p / r;
  float front = age < 0. ? 0. : .92 * (1. - exp(-age * 2.3)) + .012 * min(age, 14.);
  vec3 c = vec3(.012, .008, .02);
  if (front > .001) {
    vec2 q = p / (.22 + front);
    vec2 warp = vec2(fbm(q * 2.6 + drift), fbm(q * 2.6 + 9.4 - drift)) - .5;
    // Jets of different length give the burst its ragged outline.
    float jet = .42 + 1.05 * pow(noise(d * 2.7 + 4.), 1.5) + .35 * noise(d * 8.);
    vec2 s = q * 3.4 + warp * 2.1 - d * drift * 1.4;
    float n = fbm(s);
    float inner = fbm(s - d * .24 + vec2(.04, -.1));
    float body = smoothstep(1.04, .28, r / (front * jet) + (.5 - n) * 1.25);
    float light = clamp(.52 + (n - inner) * 3.1, .06, 1.35);
    float hue = atan(d.y, d.x) / 6.28318 + .12 + warp.x * .55 + (n - .5) * .22;
    // Grains fly outward, so the finest texture runs along the rays.
    light *= .72 + .56 * noise(d * 34. + q * 5.) * (.6 + .8 * noise(d * 90. + q * 16.));
    // Shadows turn warmer instead of muddy.
    vec3 tint = pow(powder(hue), vec3(1. + .9 * clamp(1. - light, 0., 1.)));
    vec3 lit = tint * light * (.62 + .85 * exp(-r * 2.4));
    lit += tint * tint * pow(max(light - .7, 0.), 2.) * 1.6;
    c = mix(c, lit, body);
    float heat = exp(-age * 1.7);
    c += vec3(1., .82, .55) * exp(-r * (4. + 9. * (1. - heat))) * (.42 + 2.3 * heat);
    c += vec3(1., .93, .82) * .75 * exp(-age * 9.);
  }
  // Lens streak just before and after the detonation.
  float spark = age < 0. ? smoothstep(-.5, 0., age) : exp(-age * 2.2);
  c += vec3(.55, .8, 1.) * spark * exp(-abs(p.y) * 150.) * exp(-abs(p.x) * 1.5);
  c += vec3(1.) * spark * exp(-r * 60.);
  // Keep the lower part of the frame dark enough for the text on it.
  c *= mix(1., .16, smoothstep(-.06, -.46, p.y) * smoothstep(.0, 1.2, age));
  c *= dim;
  if (pulse >= 0.) {
    vec2 o = (gl_FragCoord.xy - vec2(.5, .08) * size) / size.y;
    float ring = length(o) - pulse * 1.7;
    float edge = exp(-abs(ring) * 26.) + .35 * exp(-max(-ring, 0.) * 5.) * step(ring, 0.);
    c += powder(atan(o.y, o.x) / 3.14159 + .1) * edge * .75 * exp(-pulse * 2.5);
  }
  c += (hash(gl_FragCoord.xy + fract(drift * 91.)) - .5) / 28.;
  gl_FragColor = vec4(c, 1.);
}`;

// Every spark follows a fixed path, so the graphics card can place them all.
const sparkVertex = `
attribute vec4 seed;
attribute float tail;
uniform vec2 size, origin;
uniform float age, power, dots;
varying vec4 tint;
void main() {
  float t = age - tail * (.018 + .05 * seed.y);
  float life = .7 + seed.z * 2.6;
  float a = seed.x * 6.28318;
  float speed = (.35 + 3.4 * seed.y * seed.y) * power;
  float reach = speed * (1. - exp(-2.1 * max(t, 0.))) / 2.1;
  vec2 p = vec2(cos(a), sin(a)) * reach;
  p.y -= .11 * t * t * (1. - dots * .8);
  p += dots * .02 * vec2(sin(t * 1.3 + seed.w * 40.), cos(t + seed.x * 40.));
  float on = step(0., t) * pow(clamp(1. - age / (life * (1. + dots * 2.2)), 0., 1.), 1.3);
  vec3 hot = mix(vec3(1., .55, .12), vec3(1., .2, .45), step(.62, seed.w));
  hot = mix(hot, vec3(.3, .85, 1.), step(.86, seed.w));
  hot = mix(vec3(1., .95, .82), hot, clamp(age * 1.1, 0., 1.));
  tint = vec4(hot * on * (1. - tail), 1.);
  gl_Position = vec4((origin + p * vec2(size.y / size.x, 1.)) * 2. - 1., 0., 1.);
  gl_PointSize = (1.5 + 5. * seed.z * seed.z) * size.y / 900.;
}`;
const sparkFragment = `
precision highp float;
uniform float dots;
varying vec4 tint;
void main() {
  float k = dots > .5 ? smoothstep(.5, .1, length(gl_PointCoord - .5)) : 1.;
  gl_FragColor = vec4(tint.rgb * k, 0.);
}`;

function build(
  gl: WebGLRenderingContext,
  vertex: string,
  fragment: string,
  names: string[],
) {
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
  const at: Record<string, WebGLUniformLocation | null> = {};
  for (const name of names) at[name] = gl.getUniformLocation(program, name);
  return { program, at };
}

const streaks = 1500;
const embers = 420;
function seeds() {
  const data: number[] = [];
  for (let i = 0; i < streaks + embers; i++) {
    const seed = [0, 0, 0, 0].map(() => Math.random());
    data.push(...seed, 0);
    if (i < streaks) data.push(...seed, 1);
  }
  return new Float32Array(data);
}

const idle = { blast() {}, skip() {}, ring() {}, sparks() {}, wake() {} };

// The fuse burns for this long before the blast. blast.css uses the same delay.
const fuse = 0.5;
const center = [0.5, 0.67];

// The cloud sits behind the page. Sparks fly in front of it.
export const Blast = memo(function Blast({
  calm,
  thinking,
}: {
  calm: boolean;
  thinking: boolean;
}) {
  const back = useRef<HTMLCanvasElement>(null);
  const front = useRef<HTMLCanvasElement>(null);
  const state = useRef({ calm, thinking });
  const act = useRef(idle);
  const was = useRef({ calm, thinking });
  const [flat, setFlat] = useState(false);
  state.current = { calm, thinking };
  useEffect(() => {
    const before = was.current;
    was.current = { calm, thinking };
    if (before.calm && !calm) act.current.blast();
    if (!before.calm && calm && !thinking) act.current.skip();
    if (!before.thinking && thinking) act.current.ring();
    if (before.thinking && !thinking && calm) act.current.sparks();
    act.current.wake();
  }, [calm, thinking]);
  useEffect(() => {
    const a = back.current!,
      b = front.current!;
    const gl = a.getContext("webgl", { antialias: false, alpha: false });
    const fx = b.getContext("webgl", { antialias: true, alpha: true });
    const smoke =
      gl &&
      build(gl, triangle, cloud, [
        "size",
        "origin",
        "age",
        "drift",
        "dim",
        "pulse",
      ]);
    const spark =
      fx &&
      build(fx, sparkVertex, sparkFragment, [
        "size",
        "origin",
        "age",
        "power",
        "dots",
      ]);
    if (!gl || !fx || !smoke || !spark) {
      setFlat(true);
      return;
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 3, -1, -1, 3]),
      gl.STATIC_DRAW,
    );
    const corner = gl.getAttribLocation(smoke.program, "a");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    fx.bindBuffer(fx.ARRAY_BUFFER, fx.createBuffer());
    fx.bufferData(fx.ARRAY_BUFFER, seeds(), fx.STATIC_DRAW);
    const seed = fx.getAttribLocation(spark.program, "seed");
    const tail = fx.getAttribLocation(spark.program, "tail");
    fx.enableVertexAttribArray(seed);
    fx.enableVertexAttribArray(tail);
    fx.vertexAttribPointer(seed, 4, fx.FLOAT, false, 20, 0);
    fx.vertexAttribPointer(tail, 1, fx.FLOAT, false, 20, 16);
    fx.enable(fx.BLEND);
    fx.blendFunc(fx.ONE, fx.ONE);

    const still = matchMedia("(prefers-reduced-motion: reduce)");
    const settled = 30;
    let frame = 0,
      previous = 0,
      slow = 0,
      frozen = false,
      drift = 0,
      age = state.current.calm ? settled : -fuse,
      dim = state.current.calm ? 0.2 : 1,
      pulse = -1,
      shot = { age: age, power: 1, x: center[0], y: center[1] };
    function resize() {
      const ratio = Math.min(1, 900 / Math.max(1, a.clientWidth));
      a.width = Math.max(1, Math.round(a.clientWidth * ratio));
      a.height = Math.max(1, Math.round(a.clientHeight * ratio));
      b.width = Math.max(1, b.clientWidth);
      b.height = Math.max(1, b.clientHeight);
      gl!.viewport(0, 0, a.width, a.height);
      fx!.viewport(0, 0, b.width, b.height);
      act.current.wake();
    }
    function draw(now: number) {
      frame = 0;
      const gap = previous ? now - previous : 16;
      // Full frame rate only while something is flying.
      const rush = age < 4 || pulse >= 0 || shot.age < 3;
      if (!rush && gap < 30) {
        frame = requestAnimationFrame(draw);
        return;
      }
      previous = now;
      // Weak graphics hardware gets a still picture instead of a stuttering page.
      if (gap > 110 && gap < 2000) slow++;
      else slow = Math.max(0, slow - 0.2);
      if (slow > 8) frozen = true;
      const quiet = still.matches || frozen;
      // Long steps are allowed here so the blast keeps time with the title.
      const seconds = Math.min(gap, 400) / 1000;
      const goal = !state.current.calm
        ? 1
        : state.current.thinking
          ? 0.42
          : 0.2;
      if (quiet) {
        age = shot.age = settled;
        pulse = -1;
        dim = goal;
      } else {
        age = Math.min(settled, age + seconds);
        shot.age = Math.min(settled, shot.age + seconds);
        drift += seconds * (state.current.thinking ? 0.09 : 0.016);
        if (pulse >= 0) pulse = pulse > 2.2 ? -1 : pulse + seconds;
        dim += (goal - dim) * Math.min(1, seconds * 2.4);
        if (Math.abs(goal - dim) < 0.004) dim = goal;
      }
      const s = smoke!.at;
      gl!.uniform2f(s.size, a.width, a.height);
      gl!.uniform2f(s.origin, center[0], center[1]);
      gl!.uniform1f(s.age, age);
      gl!.uniform1f(s.drift, drift);
      gl!.uniform1f(s.dim, dim);
      gl!.uniform1f(s.pulse, pulse);
      gl!.drawArrays(gl!.TRIANGLES, 0, 3);
      const f = spark!.at;
      fx!.clearColor(0, 0, 0, 0);
      fx!.clear(fx!.COLOR_BUFFER_BIT);
      if (shot.age < 12) {
        fx!.uniform2f(f.size, b.width, b.height);
        fx!.uniform2f(f.origin, shot.x, shot.y);
        fx!.uniform1f(f.age, shot.age);
        fx!.uniform1f(f.power, shot.power);
        fx!.uniform1f(f.dots, 0);
        fx!.drawArrays(fx!.LINES, 0, streaks * 2);
        fx!.uniform1f(f.dots, 1);
        fx!.drawArrays(fx!.POINTS, streaks * 2, embers);
      }
      const resting =
        state.current.calm &&
        !state.current.thinking &&
        dim === goal &&
        pulse < 0 &&
        shot.age >= 12;
      if (!document.hidden && !quiet && !resting)
        frame = requestAnimationFrame(draw);
    }
    const wake = () => {
      if (frame) return;
      previous = 0;
      frame = requestAnimationFrame(draw);
    };
    act.current = {
      wake,
      blast() {
        age = -fuse;
        dim = 1;
        shot = { age: -fuse, power: 1, x: center[0], y: center[1] };
      },
      skip() {
        // Opening a saved chat should not have fireworks over its text.
        age = Math.max(age, 2.5);
        shot.age = settled;
      },
      ring() {
        // A quick question skips whatever is left of the opening.
        age = Math.max(age, 2.5);
        pulse = 0;
        shot = { age: 0, power: 0.55, x: 0.5, y: 0.08 };
      },
      sparks() {
        shot = { age: 0, power: 0.3, x: 0.5, y: 0.08 };
      },
    };
    const lost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(frame);
      act.current = idle;
      setFlat(true);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(a);
    a.addEventListener("webglcontextlost", lost);
    b.addEventListener("webglcontextlost", lost);
    document.addEventListener("visibilitychange", wake);
    still.addEventListener("change", wake);
    return () => {
      act.current = idle;
      cancelAnimationFrame(frame);
      observer.disconnect();
      a.removeEventListener("webglcontextlost", lost);
      b.removeEventListener("webglcontextlost", lost);
      document.removeEventListener("visibilitychange", wake);
      still.removeEventListener("change", wake);
    };
  }, []);
  return (
    <>
      <div
        className={"blastStage" + (flat ? " flat" : "") + (calm ? " calm" : "")}
        aria-hidden="true"
      >
        <canvas ref={back} />
      </div>
      <canvas className="blastSparks" ref={front} aria-hidden="true" />
    </>
  );
});
