import React, { Component, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

const STATE_COLORS = {
  attentive: "#2563EB", // Cobalt blue
  neutral: "#F59E0B", // Bright amber
  distracted: "#64748B", // Cool slate
};

// 8 seats arranged in 2 curved auditorium rows facing the speaker (+Z)
const SEAT_POSITIONS = [
  // Front row (4 seats)
  [-2.1, 0, 0.7],
  [-0.7, 0, 0.9],
  [0.7, 0, 0.9],
  [2.1, 0, 0.7],
  // Back row (4 seats, slightly elevated)
  [-2.35, 0.25, -0.95],
  [-0.8, 0.25, -0.75],
  [0.8, 0.25, -0.75],
  [2.35, 0.25, -0.95],
];

/**
 * Error boundary so non-WebGL headless environments degrade gracefully instead of crashing.
 */
class WebGLErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-52 items-center justify-center rounded-xl bg-[#EFF6FF] p-4 text-center text-xs text-[#475569]">
          3D WebGL preview is unavailable in this browser—switch to 2D View above.
        </div>
      );
    }
    return this.props.children;
  }
}

/**
 * Individual stylized 3D audience member animated every frame via `useFrame`.
 *
 * Beginner tip: `useFrame` runs ~60 times per second outside React state re-renders,
 * mutating the Three.js `group` refs directly for smooth 60fps animation.
 */
function AudienceAvatar({ position, seatIndex, state, isPlaying, isAtLongPause }) {
  const torsoRef = useRef(null);
  const headRef = useRef(null);
  const color = STATE_COLORS[state] || STATE_COLORS.neutral;
  const phase = seatIndex * 0.9;

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (!torsoRef.current || !headRef.current) return;

    const isRestless = state === "distracted" || (isAtLongPause && state !== "attentive");
    const longPauseLookDown = isAtLongPause && state !== "attentive";

    if (isRestless || longPauseLookDown) {
      // Look down and fidget side-to-side during long pauses (>1.2s) or when distracted
      headRef.current.rotation.x = THREE.MathUtils.lerp(headRef.current.rotation.x, 0.34, 0.08);
      headRef.current.rotation.y = Math.sin(t * 2.6 + phase) * 0.28;
      torsoRef.current.rotation.z = Math.cos(t * 2.1 + phase) * 0.08;
      torsoRef.current.rotation.x = THREE.MathUtils.lerp(torsoRef.current.rotation.x, 0.05, 0.08);
    } else if (state === "attentive") {
      // Gentle encouraging nod when speaker is actively talking
      const nodSpeed = isPlaying && !isAtLongPause ? 3.4 : 1.4;
      const nodAmp = isPlaying && !isAtLongPause ? 0.13 : 0.04;
      headRef.current.rotation.x = Math.sin(t * nodSpeed + phase) * nodAmp;
      headRef.current.rotation.y = THREE.MathUtils.lerp(headRef.current.rotation.y, 0, 0.08);
      torsoRef.current.rotation.x = THREE.MathUtils.lerp(torsoRef.current.rotation.x, -0.07, 0.08);
      torsoRef.current.rotation.z = Math.sin(t * 1.1 + phase) * 0.02;
    } else {
      // Neutral calm idle breathing & slight gaze shift
      headRef.current.rotation.x = Math.sin(t * 1.4 + phase) * 0.04;
      headRef.current.rotation.y = Math.sin(t * 0.7 + phase) * 0.1;
      torsoRef.current.rotation.x = THREE.MathUtils.lerp(torsoRef.current.rotation.x, 0, 0.08);
      torsoRef.current.rotation.z = Math.sin(t * 0.9 + phase) * 0.025;
    }
  });

  return (
    <group position={position}>
      {/* Minimalist auditorium seat cushion & backrest */}
      <mesh position={[0, 0.12, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.72, 0.14, 0.65]} />
        <meshStandardMaterial color="#EFF6FF" roughness={0.75} />
      </mesh>
      <mesh position={[0, 0.45, -0.28]} castShadow>
        <boxGeometry args={[0.72, 0.55, 0.1]} />
        <meshStandardMaterial color="#1E293B" roughness={0.8} />
      </mesh>

      {/* Avatar Torso & Head */}
      <group ref={torsoRef} position={[0, 0.25, 0.02]}>
        {/* Stylized rounded torso */}
        <mesh position={[0, 0.34, 0]} castShadow>
          <capsuleGeometry args={[0.22, 0.3, 8, 16]} />
          <meshStandardMaterial color={color} roughness={0.55} />
        </mesh>

        {/* Head group pivots at the neck so nodding & looking down look natural */}
        <group ref={headRef} position={[0, 0.76, 0]}>
          <mesh castShadow>
            <sphereGeometry args={[0.2, 20, 20]} />
            <meshStandardMaterial color={color} roughness={0.45} />
          </mesh>

          {/* Subtle cream eyes facing +Z (toward the speaker) */}
          <mesh position={[-0.07, 0.03, 0.17]}>
            <sphereGeometry args={[0.028, 10, 10]} />
            <meshStandardMaterial color="#FAFBF6" />
          </mesh>
          <mesh position={[0.07, 0.03, 0.17]}>
            <sphereGeometry args={[0.028, 10, 10]} />
            <meshStandardMaterial color="#FAFBF6" />
          </mesh>
        </group>
      </group>
    </group>
  );
}

/**
 * Interactive Three.js 3D Virtual Auditorium rendering 8 seated audience characters.
 */
export default function VirtualAudience3D({
  seats = [],
  isPlaying = false,
  isAtLongPause = false,
}) {
  return (
    <WebGLErrorBoundary>
      <div className="relative h-52 w-full overflow-hidden rounded-xl border border-[#CBD5E1] bg-[#F8FAFC]">
        <Canvas
          shadows
          camera={{ position: [0, 2.75, 4.9], fov: 42 }}
          dpr={[1, 1.5]}
        >
          <color attach="background" args={["#F8FAFC"]} />
          <ambientLight intensity={0.85} />
          <directionalLight position={[3, 6, 4]} intensity={1.0} castShadow />
          <directionalLight position={[-3, 3, -2]} intensity={0.35} />

          {/* Auditorium Floor */}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]} receiveShadow>
            <planeGeometry args={[10, 8]} />
            <meshStandardMaterial color="#EFF6FF" roughness={0.9} />
          </mesh>

          {/* Subtle back-row riser step */}
          <mesh position={[0, 0.125, -0.88]} receiveShadow>
            <boxGeometry args={[6.4, 0.25, 1.4]} />
            <meshStandardMaterial color="#DBEAFE" roughness={0.85} />
          </mesh>

          {/* 8 Audience Avatars */}
          {SEAT_POSITIONS.map((pos, idx) => (
            <AudienceAvatar
              key={idx}
              position={pos}
              seatIndex={idx}
              state={seats[idx] || "neutral"}
              isPlaying={isPlaying}
              isAtLongPause={isAtLongPause}
            />
          ))}

          <OrbitControls
            enableZoom={false}
            enablePan={false}
            maxPolarAngle={Math.PI / 2.2}
            minPolarAngle={Math.PI / 5}
          />
        </Canvas>

        {/* Live reaction status pill in corner */}
        <span className="pointer-events-none absolute bottom-2 right-2 rounded-full bg-[#0F172A]/80 px-2.5 py-0.5 text-[10px] font-medium text-white">
          {isAtLongPause
            ? "Long pause detected — audience restless"
            : isPlaying
              ? "Drag to orbit 3D room"
              : "Press Play to animate reactions"}
        </span>
      </div>
    </WebGLErrorBoundary>
  );
}
