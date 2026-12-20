// 章の世界で共通に使う部品（カメラ・光・ロボット・出現の動き・挿絵の札）。
// 3D解説で章を自分で書くとき、src/chapters/common.tsx にコピーして各章から import する
import React from "react";
import { useThree } from "@react-three/fiber";
import { AbsoluteFill, Easing, Img, interpolate, staticFile } from "remotion";

export const CLAMP = { extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const };
export type V3 = [number, number, number];

// frame が start から dur フレームで 0→1（ゆっくり始まりゆっくり終わる）
export const appear = (frame: number, start: number, dur = 18) =>
  interpolate(frame, [start, start + dur], [0, 1], { ...CLAMP, easing: Easing.inOut(Easing.cubic) });

// 区切りのフレームと値の組から補間する
export const keys = (frame: number, ks: Array<[number, number]>) =>
  interpolate(
    frame,
    ks.map((k) => k[0]),
    ks.map((k) => k[1]),
    { ...CLAMP, easing: Easing.inOut(Easing.cubic) },
  );

export type CamKey = { f: number; pos: V3; look: V3 };

// カメラは描画の本体で毎回設定する（useEffect に入れない）
export const CameraRig: React.FC<{ frame: number; ks: CamKey[] }> = ({ frame, ks }) => {
  const { camera } = useThree();
  const at = (i: number, sel: (k: CamKey) => V3) =>
    keys(
      frame,
      ks.map((k) => [k.f, sel(k)[i]] as [number, number]),
    );
  camera.position.set(at(0, (k) => k.pos), at(1, (k) => k.pos), at(2, (k) => k.pos));
  camera.lookAt(at(0, (k) => k.look), at(1, (k) => k.look), at(2, (k) => k.look));
  return null;
};

// 環境光・主光・主役の縁を照らす逆光
export const Lights: React.FC<{ ambient?: number; key?: string; rim?: string; keyPos?: V3 }> = ({
  ambient = 0.65,
  key = "#ffffff",
  rim = "#9be7ff",
  keyPos = [5, 8, 6],
}) => (
  <>
    <ambientLight intensity={ambient} />
    <directionalLight position={keyPos} intensity={1.3} color={key} />
    <directionalLight position={[-4, 5, -8]} intensity={0.9} color={rim} />
  </>
);

// 箱と球で作る青いロボット（どの章でも同じ見た目）
export const Robot: React.FC<{
  frame: number;
  position?: V3;
  rotY?: number;
  scale?: number;
  arm?: number; // 右腕の上げ角（ラジアン）
  color?: string;
  bob?: boolean;
}> = ({ frame, position = [0, 0, 0], rotY = 0, scale = 1, arm = 0, color = "#3b82f6", bob = true }) => {
  const y = bob ? Math.sin(frame / 12) * 0.04 : 0;
  const blink = frame % 90 < 4 ? 0.15 : 1;
  return (
    <group position={[position[0], position[1] + y, position[2]]} rotation={[0, rotY, 0]} scale={scale}>
      <mesh position={[0, 0.55, 0]}>
        <boxGeometry args={[0.8, 0.8, 0.6]} />
        <meshStandardMaterial color={color} roughness={0.4} />
      </mesh>
      <mesh position={[0, 0.6, 0.31]}>
        <boxGeometry args={[0.45, 0.25, 0.02]} />
        <meshStandardMaterial color="#e0f2fe" emissive="#22d3ee" emissiveIntensity={0.6} />
      </mesh>
      <mesh position={[0, 1.3, 0]}>
        <sphereGeometry args={[0.42, 32, 32]} />
        <meshStandardMaterial color="#dbeafe" roughness={0.3} />
      </mesh>
      {[-0.15, 0.15].map((x) => (
        <mesh key={x} position={[x, 1.35, 0.38]} scale={[1, blink, 1]}>
          <sphereGeometry args={[0.07, 16, 16]} />
          <meshStandardMaterial color="#0f172a" />
        </mesh>
      ))}
      <mesh position={[0, 1.8, 0]}>
        <cylinderGeometry args={[0.02, 0.02, 0.25]} />
        <meshStandardMaterial color="#64748b" />
      </mesh>
      <mesh position={[0, 1.95, 0]}>
        <sphereGeometry args={[0.07, 16, 16]} />
        <meshStandardMaterial color="#f97316" emissive="#f97316" emissiveIntensity={0.5 + 0.5 * Math.sin(frame / 8)} />
      </mesh>
      <group position={[-0.5, 0.85, 0]} rotation={[0, 0, -0.2]}>
        <mesh position={[0, -0.25, 0]}>
          <boxGeometry args={[0.16, 0.55, 0.16]} />
          <meshStandardMaterial color={color} />
        </mesh>
      </group>
      <group position={[0.5, 0.85, 0]} rotation={[0, 0, 0.2 + arm]}>
        <mesh position={[0, -0.25, 0]}>
          <boxGeometry args={[0.16, 0.55, 0.16]} />
          <meshStandardMaterial color={color} />
        </mesh>
      </group>
      {[-0.2, 0.2].map((x) => (
        <mesh key={x} position={[x, 0.08, 0]}>
          <boxGeometry args={[0.2, 0.16, 0.3]} />
          <meshStandardMaterial color="#1e3a8a" />
        </mesh>
      ))}
    </group>
  );
};

// 地面（大きな平面）
export const Ground: React.FC<{ color: string; size?: number; y?: number }> = ({ color, size = 60, y = 0 }) => (
  <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, y, 0]}>
    <planeGeometry args={[size, size]} />
    <meshStandardMaterial color={color} roughness={0.9} />
  </mesh>
);

// 箱を1つ置く省略形
export const Box: React.FC<{ p: V3; s: V3; c: string; e?: string; ei?: number; r?: V3; o?: number }> = ({
  p,
  s,
  c,
  e,
  ei = 0,
  r,
  o,
}) => (
  <mesh position={p} rotation={r}>
    <boxGeometry args={s} />
    <meshStandardMaterial
      color={c}
      emissive={e ?? "#000000"}
      emissiveIntensity={ei}
      transparent={o !== undefined}
      opacity={o ?? 1}
    />
  </mesh>
);

// 挿絵（agy が描いた画像）を画面の左に札として重ねる。<ThreeCanvas> の外に置く
export const Illust: React.FC<{ frame: number; src: string; from: number; to: number; side?: "left" | "right" }> = ({
  frame,
  src,
  from,
  to,
  side = "left",
}) => {
  const a = Math.min(appear(frame, from, 12), 1 - appear(frame, to - 12, 12));
  if (a <= 0) return null;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <Img
        src={staticFile(src)}
        style={{
          position: "absolute",
          [side]: 70,
          top: 230,
          width: 420,
          height: 420,
          borderRadius: 28,
          border: "6px solid white",
          boxShadow: "0 12px 30px rgba(0,0,0,0.35)",
          opacity: a,
          transform: `translateY(${(1 - a) * 30}px) rotate(${side === "left" ? -2 : 2}deg)`,
        }}
      />
    </AbsoluteFill>
  );
};
