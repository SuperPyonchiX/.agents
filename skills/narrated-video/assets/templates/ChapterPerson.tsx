// 人の部品（3D解説で章を自分で書くとき、src/chapters/person.tsx にコピーして使う）。素材のダウンロードなしで、曲線の胴体・関節のある手足・手・髪・服・靴をコードで作る
// 背の高さは約1.7（ロボットの約1.2倍）。動きは frame から計算する（stand / walk / wave / point）
import React, { useMemo } from "react";
import * as THREE from "three";

type V3 = [number, number, number];

export type PersonLook = {
  skin?: string;
  hair?: string;
  hairStyle?: "short" | "bob" | "long";
  top?: string; // 上着
  bottom?: string; // ズボン・スカート
  skirt?: boolean;
  shoes?: string;
};

export type PersonProps = PersonLook & {
  frame: number;
  position?: V3;
  rotY?: number;
  scale?: number;
  pose?: "stand" | "walk" | "wave" | "point";
  speed?: number; // 歩く速さ（1 で 1 秒に約 1 歩）
  phase?: number; // 複数人の動きをずらす
};

// 半径と高さの点列から回転体を作る（胴体・腰回り）
const lathe = (pts: Array<[number, number]>) =>
  new THREE.LatheGeometry(
    pts.map(([r, y]) => new THREE.Vector2(r, y)),
    32,
  );

const Cloth: React.FC<{ c: string }> = ({ c }) => <meshStandardMaterial color={c} roughness={0.85} />;
const Skin: React.FC<{ c: string }> = ({ c }) => <meshStandardMaterial color={c} roughness={0.55} />;

// 関節から下へ伸びる1本の肢（上が関節）
const Limb: React.FC<{ r: number; len: number; children?: React.ReactNode; mat: React.ReactNode }> = ({ r, len, mat }) => (
  <mesh position={[0, -len / 2, 0]}>
    <capsuleGeometry args={[r, len, 6, 16]} />
    {mat}
  </mesh>
);

const Hand: React.FC<{ skin: string; side: 1 | -1 }> = ({ skin, side }) => (
  <group>
    <mesh position={[0, -0.05, 0]} scale={[0.75, 1, 0.45]}>
      <sphereGeometry args={[0.058, 16, 12]} />
      <Skin c={skin} />
    </mesh>
    <mesh position={[side * -0.03, -0.035, 0.02]} rotation={[0.3, 0, side * 0.6]}>
      <capsuleGeometry args={[0.012, 0.035, 4, 8]} />
      <Skin c={skin} />
    </mesh>
  </group>
);

export const Person: React.FC<PersonProps> = ({
  frame,
  position = [0, 0, 0],
  rotY = 0,
  scale = 1,
  pose = "stand",
  speed = 1,
  phase = 0,
  skin = "#f1c7a3",
  hair = "#3b2a20",
  hairStyle = "short",
  top = "#2563eb",
  bottom = "#334155",
  skirt = false,
  shoes = "#1f2937",
}) => {
  const torso = useMemo(
    () =>
      lathe([
        [0.0, 0.0],
        [0.15, 0.0],
        [0.155, 0.08],
        [0.145, 0.18],
        [0.18, 0.32],
        [0.2, 0.42],
        [0.19, 0.5],
        [0.12, 0.55],
        [0.05, 0.57],
        [0.0, 0.57],
      ]),
    [],
  );
  const hips = useMemo(
    () =>
      skirt
        ? lathe([
            [0.0, 0.12],
            [0.15, 0.12],
            [0.2, -0.05],
            [0.26, -0.32],
            [0.0, -0.32],
          ])
        : lathe([
            [0.0, 0.1],
            [0.15, 0.1],
            [0.165, 0.0],
            [0.15, -0.08],
            [0.0, -0.08],
          ]),
    [skirt],
  );

  // 動き
  const t = (frame / 30) * speed * Math.PI * 2 * 0.5 + phase;
  const walk = pose === "walk" ? 1 : 0;
  const s = Math.sin(t);
  const thighL = walk * 0.45 * s;
  const thighR = walk * -0.45 * s;
  const kneeL = walk * Math.max(0, -Math.sin(t - 0.6)) * 0.8;
  const kneeR = walk * Math.max(0, Math.sin(t - 0.6)) * 0.8;
  const bob = walk * Math.abs(Math.cos(t)) * 0.03 + (1 - walk) * Math.sin(frame / 25 + phase) * 0.004;
  const breath = 1 + Math.sin(frame / 25 + phase) * 0.01;
  const armSwing = walk * 0.35 * s;
  // 右腕（体の +x 側）
  let shR: V3 = [-armSwing, 0, 0.08];
  let elR = 0.15 + walk * 0.25;
  if (pose === "wave") {
    shR = [0, 0, 2.5];
    elR = 0.5 + Math.sin(frame / 4 + phase) * 0.35;
  } else if (pose === "point") {
    shR = [-1.35, 0, 0.15];
    elR = 0.05;
  }
  const shL: V3 = [armSwing, 0, -0.08];
  const elL = 0.15 + walk * 0.25;
  const pelvisY = 0.88 + bob;

  const leg = (side: 1 | -1, th: number, kn: number) => (
    <group position={[side * 0.085, -0.04, 0]} rotation={[-th, 0, 0]}>
      <Limb r={0.085} len={0.36} mat={<Cloth c={skirt ? skin : bottom} />} />
      <group position={[0, -0.42, 0]} rotation={[kn, 0, 0]}>
        <Limb r={0.068} len={0.34} mat={skirt ? <Skin c={skin} /> : <Cloth c={bottom} />} />
        <mesh position={[0, -0.42, 0.04]} scale={[0.75, 0.5, 1.5]}>
          <sphereGeometry args={[0.07, 16, 12]} />
          <meshStandardMaterial color={shoes} roughness={0.4} />
        </mesh>
      </group>
    </group>
  );

  const arm = (side: 1 | -1, sh: V3, el: number) => (
    <group position={[side * 0.21, 0.47, 0]} rotation={[sh[0], sh[1], side * sh[2]]}>
      <mesh scale={[1, 0.9, 1]}>
        <sphereGeometry args={[0.075, 16, 12]} />
        <Cloth c={top} />
      </mesh>
      <Limb r={0.064} len={0.24} mat={<Cloth c={top} />} />
      <group position={[0, -0.29, 0]} rotation={[-el, 0, 0]}>
        <Limb r={0.05} len={0.22} mat={<Skin c={skin} />} />
        <group position={[0, -0.27, 0]}>
          <Hand skin={skin} side={side} />
        </group>
      </group>
    </group>
  );

  const hairMesh =
    hairStyle === "short" ? (
      <mesh position={[0, 0.02, -0.01]} scale={[1.08, 1.02, 1.1]}>
        <sphereGeometry args={[0.115, 32, 16, 0, Math.PI * 2, 0, Math.PI * 0.55]} />
        <meshStandardMaterial color={hair} roughness={0.6} side={THREE.DoubleSide} />
      </mesh>
    ) : (
      <group>
        <mesh position={[0, 0.02, -0.01]} scale={[1.1, 1.04, 1.12]}>
          <sphereGeometry args={[0.115, 32, 16, 0, Math.PI * 2, 0, Math.PI * 0.6]} />
          <meshStandardMaterial color={hair} roughness={0.6} side={THREE.DoubleSide} />
        </mesh>
      </group>
    );

  return (
    <group position={position} rotation={[0, rotY, 0]} scale={scale}>
      <group position={[0, pelvisY, 0]}>
        {/* 腰と脚 */}
        <mesh geometry={hips}>
          <Cloth c={bottom} />
        </mesh>
        {leg(1, thighR, kneeR)}
        {leg(-1, thighL, kneeL)}
        {/* 胴体（上着）。前後を薄くして人の胸の形にする */}
        <group rotation={[walk * 0.06, walk * 0.08 * s, 0]}>
          <mesh geometry={torso} scale={[1, breath, 0.68]}>
            <Cloth c={top} />
          </mesh>
          {/* 襟元 */}
          <mesh position={[0, 0.555, 0.0]} rotation={[0, 0, 0]}>
            <torusGeometry args={[0.055, 0.015, 8, 24]} />
            <Cloth c={top} />
          </mesh>
          {arm(1, shR, elR)}
          {arm(-1, shL, elL)}
          {/* 首と頭 */}
          <mesh position={[0, 0.6, 0]}>
            <cylinderGeometry args={[0.045, 0.05, 0.1, 16]} />
            <Skin c={skin} />
          </mesh>
          <group position={[0, 0.76, 0]} rotation={[pose === "wave" ? 0.05 : 0, 0, pose === "wave" ? -0.08 : 0]}>
            <mesh scale={[0.92, 1.1, 1]}>
              <sphereGeometry args={[0.115, 32, 24]} />
              <Skin c={skin} />
            </mesh>
            {/* あご */}
            <mesh position={[0, -0.07, 0.03]} scale={[0.8, 0.6, 0.8]}>
              <sphereGeometry args={[0.07, 16, 12]} />
              <Skin c={skin} />
            </mesh>
            {[-1, 1].map((x) => (
              <group key={x}>
                <mesh position={[x * 0.105, 0, 0]} scale={[0.4, 1, 0.7]}>
                  <sphereGeometry args={[0.03, 12, 8]} />
                  <Skin c={skin} />
                </mesh>
                <mesh position={[x * 0.04, 0.01, 0.103]} scale={[1, frame % 110 < 4 ? 0.2 : 1, 0.6]}>
                  <sphereGeometry args={[0.013, 12, 8]} />
                  <meshStandardMaterial color="#1c1917" roughness={0.3} />
                </mesh>
                <mesh position={[x * 0.04, 0.04, 0.1]} rotation={[0, 0, x * -0.15]}>
                  <boxGeometry args={[0.035, 0.007, 0.01]} />
                  <meshStandardMaterial color={hair} />
                </mesh>
              </group>
            ))}
            <mesh position={[0, -0.02, 0.112]} scale={[0.7, 1, 0.8]}>
              <sphereGeometry args={[0.015, 12, 8]} />
              <Skin c={skin} />
            </mesh>
            <mesh position={[0, -0.055, 0.1]} rotation={[0, 0, Math.PI]}>
              <torusGeometry args={[0.018, 0.004, 6, 12, Math.PI]} />
              <meshStandardMaterial color="#9f1239" />
            </mesh>
            {/* 髪は後ろへ傾けて、前の縁を額の上に置く */}
            <group rotation={[-0.5, 0, 0]} position={[0, 0.01, -0.015]}>{hairMesh}</group>
            {/* 後ろ髪は傾けず、顔の前に出ないよう後ろ寄りに置く */}
            {hairStyle !== "short" ? (
              <mesh position={[0, hairStyle === "long" ? -0.1 : -0.04, -0.055]} scale={[1.12, 1, 0.6]}>
                <capsuleGeometry args={[0.11, hairStyle === "long" ? 0.22 : 0.06, 6, 16]} />
                <meshStandardMaterial color={hair} roughness={0.6} />
              </mesh>
            ) : null}
          </group>
        </group>
      </group>
    </group>
  );
};
