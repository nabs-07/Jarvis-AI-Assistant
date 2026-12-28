from enum import Enum


class State(Enum):
    STANDBY = "STANDBY"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    EXECUTING = "EXECUTING"
    RESPONDING = "RESPONDING"


# Main accent color for each state
STATE_COLORS = {
    State.STANDBY: "#0fb5c9",
    State.LISTENING: "#00e5ff",
    State.THINKING: "#a86bff",
    State.EXECUTING: "#ffb020",
    State.RESPONDING: "#4df3ff",
}

# How fast the eyes/core pulse (higher = faster)
PULSE_SPEED = {
    State.STANDBY: 1.2,
    State.LISTENING: 3.0,
    State.THINKING: 5.0,
    State.EXECUTING: 6.0,
    State.RESPONDING: 4.0,
}

# How fast the outer rings rotate (degrees per second)
RING_SPEED = {
    State.STANDBY: 6,
    State.LISTENING: 18,
    State.THINKING: 70,
    State.EXECUTING: 110,
    State.RESPONDING: 30,
}