import type { RobotSnapshot } from "@/types";

export default function RobotSelector({
  robots,
  value,
  onChange,
  label = "Robot",
  className,
  id = "robot-select",
}: {
  robots: RobotSnapshot[] | null;
  value: string;
  onChange: (robotId: string) => void;
  label?: string;
  className?: string;
  id?: string;
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="label">
        {label}
      </label>
      <select
        id={id}
        className="select min-w-52"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={!robots || robots.length === 0}
      >
        {(robots ?? []).map((robot) => (
          <option key={robot.robot_id} value={robot.robot_id}>
            {robot.name === robot.robot_id
              ? robot.robot_id
              : `${robot.robot_id} · ${robot.name}`}{" "}
            · {robot.status}
          </option>
        ))}
        {!robots?.length ? <option value={value}>Robot-01</option> : null}
      </select>
    </div>
  );
}
