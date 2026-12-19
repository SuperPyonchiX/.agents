# 作業指示: 〔章id〕「〔章の題〕」の3Dの世界を作る

このプロジェクトは Remotion（React で動画を作る）の解説動画。あなたの担当は1章分の3Dの映像だけ。
ナレーション・字幕・画面上の札（日付・章名・進み具合）は別に用意してあるので作らない。

## 作るもの

1. `src/chapters/〔章id〕.tsx` を1つ作る。`export default` で引数なしの React コンポーネントを出す
2. 〔画像が要るときだけ残す〕画像生成ツールで次の画像を作る。保存先は気にしなくてよい（後で回収する）。文字は入れない。作った画像は `src/chapters/〔章id〕.tsx` から参照しない
   - 〔例: 古い研究室の黒板の絵。16:9。温かい色〕

これ以外のファイルを作らない・変えない。`package.json` を変えない。コマンドは実行できない設定なので、試しに実行しようとしない。

## この章の中身（ナレーションの順）

章の長さは 〔章の総フレーム〕 フレーム（30fps、約〔秒〕秒）。フレームは章の頭からの通し番号。

| シーン | フレーム | ナレーション（字幕） | 画面で見せたいこと |
|---|---|---|---|
| 〔s04〕 | 〔0〜179〕 | 〔字幕の文〕 | 〔例: ロボットが机で新聞を読んでいる。カメラはゆっくり寄る〕 |

## 見た目の方向

- 世界: 〔例: 夜のネオン街。看板が並ぶ大通りをカメラが前へ進む〕
- 色: 〔例: 背景は紺 #0b1026、看板はシアン #22d3ee とオレンジ #f97316〕
- 形はプリミティブ（箱・球・円柱・平面）の組み合わせで作る。キャラクターも箱と球で作る（デフォルメした可愛い形）
- シーンが替わるところで、カメラか被写体の動きで「次の話に移った」と分かるようにする（カメラの移動先を変える、看板が点く、など）
- 夜や暗い配色にしてよいが、背景を真っ黒にしない（背景色は黒より一段明るい色にし、`ambientLight` は 0.5 以上）。主役（キャラクター・看板）には背後から縁を照らす光を足し、背景から浮いて見えるようにする
- 画面の下 1/4 には字幕が、左上と右上には札が重なる。大事なものは画面の中央に置く

## 守ること（守らないと動画が壊れる）

- 3D は `@remotion/three` の `<ThreeCanvas width={width} height={height}>` の中に書く。`width`・`height` は `useVideoConfig()` から取る
- **動きはすべて `useChapter().frame` から計算する。** `import { useChapter, TextSign } from "../ExplainerKit";`。`useChapter()` は `<ThreeCanvas>` の外（コンポーネントの先頭）で1回だけ呼び、`<ThreeCanvas>` の中の部品には `frame` を props で渡す（中では React の context が届かず、呼ぶと止まる）。`useFrame`（@react-three/fiber）・`requestAnimationFrame`・`Date`・`Math.random` は使わない（レンダリングのたびに絵が変わる）。乱数が要るなら frame や番号から決まる式で作る
- 時間の区切りは `interpolate(frame, [開始, 終了], [値1, 値2], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })`（remotion から import）で書く
- 光は `ambientLight` と `directionalLight` を必ず入れる
- 日本語の文字を3Dの中に出すときは `<TextSign text="..." width={3} position={[x, y, z]} />` を使う（改行は `\n`、`glow` でネオン風）。drei の `Text` や外部フォントは使わない
- 外部の3Dモデル・テクスチャ・URL を読み込まない。画像を使うときは `public/` にある既存のファイルだけを `<Img src={staticFile("...")} />` で 3D の外（`AbsoluteFill` の上）に重ねる
- 型エラーを出さない（TypeScript）。使ってよい import は `react`・`remotion`・`@remotion/three`・`three`・`@react-three/fiber`（`useFrame` 以外）・`../ExplainerKit` だけ

## 手本（形だけ。中身は上の方向に合わせて作り直す）

```tsx
import React from "react";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { interpolate, useVideoConfig } from "remotion";
import { useChapter, TextSign } from "../ExplainerKit";

const CLAMP = { extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const };

// カメラは <ThreeCanvas> の中の部品で、props の frame から毎回（描画の本体で）設定する。
// useEffect に入れない（シーンが替わった直後の1コマが既定のカメラで描かれ、境目で飛ぶ）
const CameraRig: React.FC<{ frame: number }> = ({ frame }) => {
  const { camera } = useThree();
  const z = interpolate(frame, [0, 300], [12, 6], CLAMP);
  camera.position.set(0, 2, z);
  camera.lookAt(0, 1, 0);
  return null;
};

const World: React.FC = () => {
  const { width, height } = useVideoConfig();
  const { frame } = useChapter(); // <ThreeCanvas> の外で呼ぶ
  const glow = interpolate(frame, [120, 140], [0, 1], CLAMP); // 120 フレーム目で看板が点く
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 45 }}>
      <CameraRig frame={frame} />
      <color attach="background" args={["#0b1026"]} />
      <ambientLight intensity={0.6} />
      <directionalLight position={[5, 8, 5]} intensity={1.2} />
      <mesh position={[0, 0.5, 0]}>
        <boxGeometry args={[1, 1, 1]} />
        <meshStandardMaterial color="#3b82f6" />
      </mesh>
      {glow > 0 ? (
        <TextSign text="見出し" width={3} position={[0, 2.5, -2]} glow color="#22d3ee" background="transparent" />
      ) : null}
    </ThreeCanvas>
  );
};
export default World;
```
