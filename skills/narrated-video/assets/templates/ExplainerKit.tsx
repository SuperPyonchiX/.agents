// 3D解説（章ごとに3Dの世界を作る解説動画）の部品。NarratedVideo.tsx と同じ src/ にコピーする。
// - chapters.json（章とシーンの対応・日付ラベル・出典バッジ）と timeline.json だけを見て章の位置を決める
// - 章の世界（src/chapters/<章id>.tsx）は useChapter().frame で動かす。章の中でシーンが替わっても
//   frame は途切れないので、カメラは章の頭から終わりまで1本でつながる
// - 画面の上の札（左上: 日付と章名、右上: 章の進み具合、出典バッジ）はここで描く。章の世界には描かせない
// 使い方: NarratedVideo.tsx の SCENE_VISUALS を { ...chapterVisuals({ c1: C1, c2: C2 }) } にし、FADE_FRAMES を 0 にする
import React, { createContext, useContext, useMemo } from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import * as THREE from "three";
// fiber の JSX 型（<mesh> など）を読み込ませる。章が1つも無い下準備の時点でも tsc を通すため
import type {} from "@react-three/fiber";
import chaptersFile from "./chapters.json";
import timeline from "./timeline.json";

type Row = { id: string; from: number; duration: number };
type ChapterDef = { id: string; title: string; scenes: string[] };
type ChapterInfo = {
  id: string;
  title: string;
  index: number; // 0 始まり
  total: number;
  from: number; // 動画全体での章の開始フレーム
  duration: number; // 章の長さ（フレーム）
  offset: number; // 章の頭からこのシーンの頭までのフレーム
  sceneId: string;
};

const rows = timeline.scenes as Row[];
const chapters = chaptersFile.chapters as ChapterDef[];
const DATE_LABEL: string = (chaptersFile as { dateLabel?: string }).dateLabel ?? "";
const BADGES: Record<string, string> = (chaptersFile as { badges?: Record<string, string> }).badges ?? {};
const CHAPTER_FADE = 12; // 章の頭で世界をフェードインするフレーム数

const ChapterCtx = createContext<ChapterInfo | null>(null);

// 章の世界の中で使う。frame は章の頭からの通しのフレーム、progress は 0→1
export const useChapter = () => {
  const info = useContext(ChapterCtx);
  if (!info) throw new Error("useChapter は chapterVisuals で包まれた章の中でだけ使う");
  const frame = useCurrentFrame() + info.offset;
  return { ...info, frame, progress: Math.min(frame / info.duration, 1) };
};

const span = (c: ChapterDef) => {
  const own = rows.filter((r) => c.scenes.includes(r.id));
  if (own.length !== c.scenes.length) {
    const lost = c.scenes.filter((id) => !rows.some((r) => r.id === id));
    throw new Error(`chapters.json の ${lost.join(",")} が timeline.json に無い`);
  }
  const from = Math.min(...own.map((r) => r.from));
  const end = Math.max(...own.map((r) => r.from + r.duration));
  return { from, duration: end - from };
};

const chip: React.CSSProperties = {
  background: "rgba(255,255,255,0.92)",
  color: "#1f2937",
  borderRadius: 18,
  padding: "10px 22px",
  fontSize: 30,
  fontWeight: 700,
  boxShadow: "0 4px 14px rgba(0,0,0,0.25)",
};

export const ChapterHud: React.FC = () => {
  const { index, total, title, sceneId } = useChapter();
  const badge = BADGES[sceneId];
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <div style={{ position: "absolute", left: 40, top: 32, display: "flex", gap: 14 }}>
        {DATE_LABEL ? <div style={chip}>{DATE_LABEL}</div> : null}
        <div style={{ ...chip, fontWeight: 600 }}>{`${index + 1}/${total}  ${title}`}</div>
      </div>
      <div style={{ position: "absolute", right: 40, top: 40, display: "flex", gap: 12 }}>
        {chapters.map((c, i) => (
          <div
            key={c.id}
            style={{
              width: 20,
              height: 20,
              borderRadius: 10,
              background: i <= index ? "#f97316" : "rgba(255,255,255,0.35)",
              outline: i === index ? "3px solid white" : "none",
            }}
          />
        ))}
      </div>
      {badge ? (
        <div style={{ ...chip, position: "absolute", right: 40, top: 84, fontSize: 24, padding: "8px 18px" }}>
          {badge}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

// 章 id → 章の世界のコンポーネント を受け取り、シーン id → 画面 の表を作る
export function chapterVisuals(worlds: Record<string, React.FC>): Record<string, React.FC<{ text: string }>> {
  const out: Record<string, React.FC<{ text: string }>> = {};
  const wrong = rows.filter((r) => chapters.filter((c) => c.scenes.includes(r.id)).length !== 1).map((r) => r.id);
  if (wrong.length) throw new Error(`chapters.json で ${wrong.join(",")} がどの章にも無いか、2つの章に入っている`);
  chapters.forEach((c, index) => {
    const s = span(c);
    const World = worlds[c.id];
    for (const sceneId of c.scenes) {
      const row = rows.find((r) => r.id === sceneId)!;
      const info: ChapterInfo = {
        id: c.id,
        title: c.title,
        index,
        total: chapters.length,
        from: s.from,
        duration: s.duration,
        offset: row.from - s.from,
        sceneId,
      };
      const Visual: React.FC<{ text: string }> = () => {
        const opacity = interpolate(useCurrentFrame() + info.offset, [0, CHAPTER_FADE], [0, 1], {
          extrapolateRight: "clamp",
        });
        return (
          <ChapterCtx.Provider value={info}>
            <AbsoluteFill style={{ opacity }}>{World ? <World /> : null}</AbsoluteFill>
            <ChapterHud />
          </ChapterCtx.Provider>
        );
      };
      out[sceneId] = Visual;
    }
  });
  return out;
}

// 3D の中に置く日本語の看板。2D キャンバスに文字を描いてテクスチャにするので、
// フォントの読み込み待ちが無く、毎フレーム同じ絵になる。<ThreeCanvas> の中で使う
export const TextSign: React.FC<{
  text: string;
  width?: number; // ワールド座標での幅。高さは文字の比で決まる
  color?: string;
  background?: string;
  glow?: boolean; // ネオン風に光らせる
  position?: [number, number, number];
  rotation?: [number, number, number];
}> = ({ text, width = 3, color = "#1f2937", background = "#ffffff", glow = false, position, rotation }) => {
  const { texture, aspect } = useMemo(() => {
    const lines = text.split("\n");
    const fontPx = 96;
    const pad = 48;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d")!;
    ctx.font = `700 ${fontPx}px 'Yu Gothic UI', 'Meiryo', 'Hiragino Sans', 'Noto Sans JP', sans-serif`;
    const w = Math.ceil(Math.max(...lines.map((l) => ctx.measureText(l).width))) + pad * 2;
    const h = lines.length * fontPx * 1.3 + pad * 2;
    canvas.width = w;
    canvas.height = h;
    if (background !== "transparent") {
      ctx.fillStyle = background;
      ctx.fillRect(0, 0, w, h);
    }
    ctx.font = `700 ${fontPx}px 'Yu Gothic UI', 'Meiryo', 'Hiragino Sans', 'Noto Sans JP', sans-serif`;
    ctx.fillStyle = color;
    ctx.textBaseline = "middle";
    ctx.textAlign = "center";
    if (glow) {
      ctx.shadowColor = color;
      ctx.shadowBlur = 24;
    }
    lines.forEach((l, i) => ctx.fillText(l, w / 2, pad + fontPx * 1.3 * (i + 0.5)));
    const t = new THREE.CanvasTexture(canvas);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 8;
    return { texture: t, aspect: h / w };
  }, [text, color, background, glow]);
  return (
    <mesh position={position} rotation={rotation}>
      <planeGeometry args={[width, width * aspect]} />
      {glow ? (
        <meshBasicMaterial map={texture} transparent toneMapped={false} />
      ) : (
        <meshStandardMaterial map={texture} transparent />
      )}
    </mesh>
  );
};
