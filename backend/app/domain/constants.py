from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RobotDefinition:
    id: str
    profile: str
    scenario_key: str
    scenario_description: str
    configuration_id: str = "mycobot_280_pi"
    tool_id: str = "none"
    platform: str = "arm"
    display_model: str = "myCobot 280 Pi"


ROBOT_DEFINITIONS: tuple[RobotDefinition, ...] = (
    RobotDefinition(
        "Robot-01",
        "Healthy baseline",
        "healthy",
        "QA arm serving as the healthy reference with ordinary noise.",
        configuration_id="mycobot_280_pi_adaptive_gripper",
        tool_id="adaptive_gripper",
        platform="arm",
        display_model="myCobot 280 Pi",
    ),
    RobotDefinition(
        "Robot-02",
        "Temperature drift demo",
        "temperature",
        "QA arm demo profile: simulated temperature rises over the scenario timeline.",
        platform="arm",
        display_model="myCobot 280 Pi",
    ),
    RobotDefinition(
        "Robot-03",
        "Mobile manipulation cell",
        "healthy",
        "Composite cell: myCobot 280 Pi with no separate pedestal — bolted directly onto the myAGV 2023 deck at 90° to the chassis axis. AGV battery, lidar, navigation and classification are assessed alongside arm telemetry.",
        configuration_id="mycobot_280_pi_adaptive_gripper",
        tool_id="adaptive_gripper",
        platform="composite",
        display_model="myCobot 280 Pi + myAGV 2023",
    ),
)

ROBOT_IDS: tuple[str, ...] = tuple(robot.id for robot in ROBOT_DEFINITIONS)
ROBOT_BY_ID = {robot.id: robot for robot in ROBOT_DEFINITIONS}

JOINT_LIMITS_DEG: tuple[tuple[float, float], ...] = (
    (-168.0, 168.0),
    (-140.0, 140.0),
    (-150.0, 150.0),
    (-150.0, 150.0),
    (-165.0, 165.0),
    (-180.0, 180.0),
)
JOINT_LIMITS_NOTE = (
    "Simulator motion envelope, not a verified hardware limit. "
    "Check the current myCobot 280 Pi datasheet before commanding a physical arm."
)

MODES = ("AUTO", "MANUAL", "IDLE", "MAINTENANCE")
TASKS = (
    "pick_and_place",
    "palletizing",
    "inspection",
    "idle",
    "manual_jog",
)

ALERT_SEVERITIES = ("info", "warning", "critical")
ALERT_STATUSES = ("open", "acknowledged", "resolved")
RISK_CATEGORIES = ("Unknown", "Low", "Medium", "High")

DATA_SOURCE_MOCK = "simulated"
DATA_SOURCE_EXTERNAL = "external"

SIMULATION_ONLY_WITH_MOCK = "Simulation controls are only available with the mock telemetry provider."

MODEL_LIMITATIONS: tuple[str, ...] = (
    "The anomaly model is trained on synthetic normal-operation windows, not on physical robot data.",
    "Scores are relative novelty indicators, not calibrated probabilities of failure.",
    "No failure labels or validated degradation histories are available, so failure probability and remaining useful life are not reported.",
    "Feature contributions explain model score changes. They do not prove cause and effect.",
    "All mock signals are simulated; temperature, vibration, and current are not measurements from the physical robots.",
)


@dataclass(frozen=True)
class ScenarioDefinition:
    key: str
    label: str
    description: str


MANUAL_SCENARIOS: tuple[ScenarioDefinition, ...] = (
    ScenarioDefinition(
        "temperature",
        "Temperature spike",
        "Injects a simulated temperature excursion for the requested duration.",
    ),
    ScenarioDefinition(
        "vibration",
        "Vibration spike",
        "Injects elevated simulated vibration for the requested duration.",
    ),
    ScenarioDefinition(
        "current",
        "Current spikes",
        "Injects intermittent simulated joint-current spikes.",
    ),
    ScenarioDefinition(
        "tracking",
        "Tracking error",
        "Injects simulated joint tracking error and irregular motion.",
    ),
    ScenarioDefinition(
        "communication",
        "Communication outage",
        "Drops telemetry records and raises simulated latency.",
    ),
    ScenarioDefinition("mixed", "Mixed anomaly", "Combines several simulated deviations."),
)

SCENARIO_BY_KEY = {scenario.key: scenario for scenario in MANUAL_SCENARIOS}
