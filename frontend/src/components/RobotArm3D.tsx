import { OrbitControls } from "@react-three/drei";
import { Canvas, useFrame } from "@react-three/fiber";
import { Activity, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import URDFLoader, { type URDFRobot } from "urdf-loader";
import type { RiskCategory } from "@/types";

const MODEL_BASE = `${import.meta.env.BASE_URL}robot`;
const URDF_URL = `${MODEL_BASE}/urdf/mycobot_280_pi/mycobot_280_pi.urdf`;
const AGV_STL_URL = `${import.meta.env.BASE_URL}assets/myagv.stl`;

const JOINT_BINDINGS = [
  { urdf: "joint2_to_joint1", telemetry: "j1" },
  { urdf: "joint3_to_joint2", telemetry: "j2" },
  { urdf: "joint4_to_joint3", telemetry: "j3" },
  { urdf: "joint5_to_joint4", telemetry: "j4" },
  { urdf: "joint6_to_joint5", telemetry: "j5" },
  { urdf: "joint6output_to_joint6", telemetry: "j6" },
] as const;

const HOME_JOINTS = { j1: 0, j2: 0, j3: 0, j4: 0, j5: 0, j6: 0 };
const GRIPPER_OPEN = 0.15;

let cachedWebglSupport: boolean | null = null;

function hasWebglSupport(): boolean {
  if (cachedWebglSupport !== null) return cachedWebglSupport;
  try {
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("webgl2") ?? canvas.getContext("webgl");
    cachedWebglSupport = Boolean(context);
    context?.getExtension("WEBGL_lose_context")?.loseContext();
  } catch {
    cachedWebglSupport = false;
  }
  return cachedWebglSupport;
}

function accentForRisk(category: RiskCategory): string {
  switch (category) {
    case "Low":
      return "#248a3d";
    case "Medium":
      return "#e08600";
    case "High":
      return "#ff3b30";
    default:
      return "#0071e3";
  }
}

function normalizeAngle(value: number | null | undefined): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  return THREE.MathUtils.degToRad(THREE.MathUtils.clamp(value, -180, 180));
}

function fitRobot(robot: URDFRobot) {
  robot.rotation.set(-Math.PI / 2, 0, 0);
  robot.updateMatrixWorld(true);

  const bounds = new THREE.Box3().setFromObject(robot);
  const size = bounds.getSize(new THREE.Vector3());
  if (!Number.isFinite(size.y) || size.y <= 0) return;

  robot.scale.setScalar(1.9 / size.y);
  robot.updateMatrixWorld(true);
  bounds.setFromObject(robot);
  robot.position.y -= bounds.min.y;
}

function applyJointTargets(
  robot: URDFRobot,
  joints: Record<string, number | null | undefined>,
  blend = 1,
) {
  for (const binding of JOINT_BINDINGS) {
    const joint = robot.joints[binding.urdf];
    if (!joint) continue;
    joint.ignoreLimits = true;
    const target = normalizeAngle(joints[binding.telemetry]);
    const current = joint.jointValue?.[0] ?? 0;
    joint.setJointValue(blend >= 1 ? target : THREE.MathUtils.lerp(current, target, blend));
  }

  const gripper = robot.joints["gripper_controller"];
  if (gripper) {
    gripper.ignoreLimits = true;
    gripper.setJointValue(GRIPPER_OPEN);
  }
}

function RobotArmModel({
  joints,
  onStatusChange,
  mountY = 0,
  /** World yaw for the arm root. Composite cells share the AGV heading (0). */
  yawOffset = Math.PI / 4,
}: {
  joints: Record<string, number | null | undefined>;
  onStatusChange: (status: "loading" | "ready" | "error") => void;
  mountY?: number;
  yawOffset?: number;
}) {
  const [robot, setRobot] = useState<URDFRobot | null>(null);
  const latestJoints = useRef(joints);

  useEffect(() => {
    latestJoints.current = joints;
  }, [joints]);

  useEffect(() => {
    let cancelled = false;
    let loadedModel: URDFRobot | null = null;
    let assetsReady = false;
    let finished = false;
    let retryTimer: number | undefined;
    const manager = new THREE.LoadingManager();
    const loader = new URDFLoader(manager);
    loader.parseCollision = false;
    loader.packages = { mycobot_description: MODEL_BASE };

    const finalize = () => {
      if (cancelled || finished || !loadedModel || !assetsReady) return;
      finished = true;
      fitRobot(loadedModel);
      applyJointTargets(loadedModel, latestJoints.current);
      loadedModel.updateMatrixWorld(true);
      setRobot(loadedModel);
      onStatusChange("ready");
    };

    manager.onLoad = () => {
      assetsReady = true;
      finalize();
    };

    loader.load(
      URDF_URL,
      (model) => {
        if (cancelled) return;
        loadedModel = model;
        model.traverse((child) => {
          if (child instanceof THREE.Mesh) {
            child.castShadow = true;
            child.receiveShadow = true;
          }
        });
        retryTimer = window.setTimeout(finalize, 0);
      },
      undefined,
      () => {
        if (!cancelled) onStatusChange("error");
      },
    );

    return () => {
      cancelled = true;
      if (retryTimer !== undefined) window.clearTimeout(retryTimer);
    };
  }, [onStatusChange]);

  useFrame((_, delta) => {
    if (!robot) return;
    const alpha = 1 - Math.exp(-8 * Math.min(delta, 0.1));
    applyJointTargets(robot, latestJoints.current, alpha);
  });

  if (!robot) return null;

  return (
    <group rotation={[0, yawOffset, 0]} position={[0, mountY, 0]}>
      <primitive object={robot} />
    </group>
  );
}

function BaseAccent({ accent }: { accent: string }) {
  return (
    <group>
      <mesh position={[0, -0.02, 0]} receiveShadow>
        <cylinderGeometry args={[0.32, 0.36, 0.04, 64]} />
        <meshStandardMaterial color="#1d1d1f" metalness={0.35} roughness={0.55} />
      </mesh>
      <mesh position={[0, 0.006, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[0.265, 0.285, 72]} />
        <meshBasicMaterial color={accent} transparent opacity={0.9} toneMapped={false} />
      </mesh>
      <pointLight position={[0, 0.25, 0]} intensity={0.65} distance={1.4} color={accent} />
    </group>
  );
}

/**
 * myAGV 2023 — manufacturer mesh exported from MyAGV.FCStd → STL.
 * CAD mm, Z-up: overall ~230 × 332 × 131 (wheels to z=-17.5, deck top z=113).
 * Scaled into the arm world frame (fitRobot arm height 1.9 ≈ 0.45 m real → ×4.2).
 *
 * Colors match the field photo: charcoal deck plate, gray chassis sides,
 * dark mecanum tires with light rollers. The myCobot sits directly on the
 * deck (no separate pedestal).
 */
const AGV_SCALE = 4.2;
/** Deck height above wheel contact: (113 − (−17.5)) mm × scale. */
export const AGV_DECK_TOP_Y = ((113 - -17.5) / 1000) * AGV_SCALE;

/** Chassis sides gray; deck top charcoal; tires near-black; rollers light. */
const AGV_BODY_COLOR = "#6e7073";
const AGV_DECK_COLOR = "#2c2c2e";
const AGV_WHEEL_COLOR = "#1a1a1c";
const AGV_ROLLER_COLOR = "#d4d4d6";
/** CAD body half-width 100 mm; belly at z=2 mm (wheels reach z=-17.5). */
const AGV_BODY_HALF_W = (100 / 1000) * AGV_SCALE;
const AGV_BODY_BOTTOM = ((2 - -17.5) / 1000) * AGV_SCALE;

function prepareAgvGeometry(raw: THREE.BufferGeometry): THREE.BufferGeometry {
  const geometry = raw.clone();
  // CAD Z-up → three.js Y-up (length ends up along −Z; yaw handles heading)
  geometry.rotateX(-Math.PI / 2);
  geometry.computeBoundingBox();
  const box = geometry.boundingBox;
  if (box) {
    const cx = (box.min.x + box.max.x) / 2;
    const cz = (box.min.z + box.max.z) / 2;
    // center XZ, rest wheels on y=0
    geometry.translate(-cx, -box.min.y, -cz);
  }
  const s = AGV_SCALE / 1000;
  geometry.scale(s, s, s);
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();

  // STL has no material split — paint by position to match the field photo.
  const body = new THREE.Color(AGV_BODY_COLOR);
  const deck = new THREE.Color(AGV_DECK_COLOR);
  const wheel = new THREE.Color(AGV_WHEEL_COLOR);
  const roller = new THREE.Color(AGV_ROLLER_COLOR);
  const pos = geometry.getAttribute("position");
  const colors = new Float32Array(pos.count * 3);
  const c = new THREE.Color();
  // Body top plate sits near deck height; keep a margin below the very top edge.
  const deckY = AGV_DECK_TOP_Y * 0.78;
  for (let i = 0; i < pos.count; i += 1) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const isWheel = Math.abs(x) > AGV_BODY_HALF_W || y < AGV_BODY_BOTTOM - 1e-4;
    if (isWheel) {
      // Mecanum rollers are the outer/light ring of each wheel.
      const isRoller = Math.abs(x) > AGV_BODY_HALF_W + AGV_SCALE * 0.012;
      c.copy(isRoller ? roller : wheel);
    } else if (y >= deckY) {
      c.copy(deck);
    } else {
      c.copy(body);
    }
    colors[i * 3] = c.r;
    colors[i * 3 + 1] = c.g;
    colors[i * 3 + 2] = c.b;
  }
  geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  raw.dispose();
  return geometry;
}

function MyAgvBase({ accent }: { accent: string }) {
  const [geometry, setGeometry] = useState<THREE.BufferGeometry | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const loader = new STLLoader();
    loader.load(
      AGV_STL_URL,
      (raw) => {
        if (cancelled) {
          raw.dispose();
          return;
        }
        setGeometry(prepareAgvGeometry(raw));
      },
      undefined,
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  if (failed) {
    // Fallback: minimal box if mesh missing
    return (
      <group>
        <mesh position={[0, AGV_DECK_TOP_Y * 0.45, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.97, AGV_DECK_TOP_Y * 0.9, 1.4]} />
          <meshStandardMaterial color="#3a3a40" metalness={0.45} roughness={0.45} />
        </mesh>
        <pointLight
          position={[0, AGV_DECK_TOP_Y + 0.2, 0]}
          intensity={0.55}
          distance={2}
          color={accent}
        />
      </group>
    );
  }

  if (!geometry) return null;

  return (
    <group>
      <mesh geometry={geometry} castShadow receiveShadow>
        <meshStandardMaterial vertexColors metalness={0.4} roughness={0.55} />
      </mesh>
      {/* subtle risk stripe on front bumper (field unit has none — keep thin) */}
      <mesh
        position={[
          0,
          AGV_DECK_TOP_Y * 0.42,
          geometry.boundingBox ? geometry.boundingBox.max.z * 0.98 : 0.68,
        ]}
      >
        <boxGeometry args={[0.55, 0.018, 0.015]} />
        <meshBasicMaterial color={accent} toneMapped={false} transparent opacity={0.85} />
      </mesh>
      <pointLight
        position={[0, AGV_DECK_TOP_Y + 0.25, 0]}
        intensity={0.45}
        distance={2.5}
        color={accent}
      />
    </group>
  );
}

export type RobotStreamStatus = "live" | "stale" | "fallback";

export default function RobotArm3D({
  joints,
  riskCategory,
  heightClassName = "h-[340px] sm:h-[420px]",
  streamStatus = "fallback",
  platform = "arm",
  agvPose = null,
}: {
  joints: Record<string, number | null | undefined>;
  riskCategory: RiskCategory | string;
  heightClassName?: string;
  streamStatus?: RobotStreamStatus;
  platform?: "arm" | "composite";
  agvPose?: { x: number; y: number; yaw: number } | null;
}) {
  const accent = accentForRisk(riskCategory as RiskCategory);
  const isComposite = platform === "composite";
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [previewHome, setPreviewHome] = useState(false);
  const [webglAvailable] = useState(hasWebglSupport);
  const displayedJoints = previewHome ? HOME_JOINTS : joints;

  if (!webglAvailable) {
    return (
      <div
        className={`relative grid ${heightClassName} w-full place-items-center overflow-hidden border border-slate-700 bg-slate-900 p-4`}
      >
        <div className="max-w-xs border border-slate-700 bg-surface-950 p-4 text-center">
          <div className="mono-label">[3D unavailable]</div>
          <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
            WebGL is disabled in this browser. Joint telemetry and the condition snapshot remain
            available.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`relative ${heightClassName} w-full overflow-hidden border border-slate-700 bg-slate-900`}
      role="img"
      aria-label={
        isComposite
          ? "3D model of the myCobot 280 Pi with no separate base, bolted directly onto the myAGV 2023 deck and aligned with the chassis heading."
          : "3D model of the myCobot 280 Pi at its latest joint angles."
      }
    >
      <Canvas
        dpr={[1, 2]}
        shadows
        frameloop="always"
        camera={{ position: [-2.15, 1.6, 2.55], fov: 36, near: 0.05, far: 50 }}
        gl={{ antialias: true, alpha: true, toneMappingExposure: 0.95 }}
      >
        <hemisphereLight args={["#ffffff", "#dbe3ee", 0.6]} />
        <ambientLight intensity={0.32} />
        <directionalLight
          position={[4, 7, 4]}
          intensity={1.55}
          castShadow
          shadow-mapSize-width={1024}
          shadow-mapSize-height={1024}
        />
        <directionalLight position={[4, 2, -3]} intensity={0.42} color="#cce4ff" />
        {isComposite ? (
          // One vehicle frame: AGV mesh + arm share pose so the base never
          // detaches from the deck (field photo: arm bolted straight on).
          <group
            position={[(agvPose?.x ?? 0), 0, agvPose?.y ?? 0]}
            rotation={[0, agvPose?.yaw ?? 0, 0]}
          >
            <MyAgvBase accent={accent} />
            {/* Field photo: arm sits 90° to the chassis forward axis. */}
            <RobotArmModel
              joints={displayedJoints}
              onStatusChange={setStatus}
              mountY={AGV_DECK_TOP_Y}
              yawOffset={Math.PI / 2}
            />
          </group>
        ) : (
          <>
            <RobotArmModel joints={displayedJoints} onStatusChange={setStatus} />
            <BaseAccent accent={accent} />
          </>
        )}
        <gridHelper args={[8, 16, "#d2d2d7", "#f0f0f2"]} position={[0, -0.045, 0]} />
        <OrbitControls
          makeDefault
          enablePan={false}
          minDistance={1.5}
          maxDistance={6}
          minPolarAngle={0.25}
          maxPolarAngle={Math.PI / 2.05}
          target={[0, 0.78, 0]}
        />
      </Canvas>

      {status !== "ready" ? (
        <div className="pointer-events-none absolute inset-0 grid place-items-center">
          <div className="border border-slate-700 bg-surface-950 px-3 py-1.5 text-[10px] text-slate-500">
            {status === "error"
              ? "3D model unavailable — URDF assets could not be loaded."
              : "Loading myCobot 280 Pi CAD model…"}
          </div>
        </div>
      ) : null}

      <div className="pointer-events-none absolute left-3 top-3 border border-slate-700 bg-surface-950/90 px-2 py-1 text-[8px] uppercase tracking-[0.14em] text-slate-500">
        {isComposite
          ? "no separate base · arm direct on myAGV deck · 90° to chassis"
          : "myCobot 280 Pi + adaptive gripper · manufacturer URDF"}
      </div>
      <button
        type="button"
        onClick={() => setPreviewHome((value) => !value)}
        aria-pressed={previewHome}
        title={
          previewHome
            ? "Return to the live telemetry pose"
            : "Preview the home joint pose in 3D; this does not move the physical arm"
        }
        className="absolute right-3 top-3 inline-flex items-center gap-1.5 rounded-[4px] border border-slate-700 bg-surface-950/90 px-2 py-1 text-[9px] font-medium uppercase tracking-[0.08em] text-slate-400 transition-colors hover:border-slate-500 hover:text-slate-100"
      >
        {previewHome ? (
          <Activity className="h-3 w-3" aria-hidden="true" />
        ) : (
          <RotateCcw className="h-3 w-3" aria-hidden="true" />
        )}
        {previewHome ? "Live pose" : "Home pose"}
      </button>
      <div className="pointer-events-none absolute bottom-3 left-3 flex items-center gap-2 border border-slate-700 bg-surface-950/90 px-2 py-1 text-[8px] uppercase tracking-[0.1em] text-slate-500">
        <span
          className="h-1 w-1"
          style={{ backgroundColor: previewHome ? accent : streamStatus === "live" ? "#248a3d" : "#e08600" }}
        />
        {previewHome
          ? "Home pose · 3D preview only"
          : streamStatus === "live"
            ? "Live stream · drag to orbit"
            : streamStatus === "stale"
              ? "Stream stale · holding last pose"
              : "Polling fallback · drag to orbit"}
      </div>
      <div className="pointer-events-none absolute bottom-3 right-3 border border-slate-700 bg-surface-950/90 px-2 py-1 text-[8px] uppercase tracking-[0.1em] text-slate-500">
        {isComposite
          ? "direct mount · no pedestal · gripper open"
          : "adaptive gripper · open"}
      </div>
    </div>
  );
}
