# HandRelay

[한국어](README.md) · [54-second demo](docs/assets/occlusion1.mp4) · [Control console](docs/assets/console.png) · [GitHub Actions](https://github.com/nowead/HandRelay/actions/workflows/ci.yml)

HandRelay lets a person steer a simulated Panda arm with a webcam. If tracking drops out, the controller stops sending motion commands. Pressing Space again anchors control to the new hand position. The system records the input and robot state separately so a control change can be tested against the same sequence of hand movements.

[![Unreal replay of the arm and block just after tracking is lost](docs/assets/occlusion1.png)](docs/assets/occlusion1.mp4)

In the recorded trial above, the last valid input arrived at **19.682 s**. The controller stopped sending commands at **19.901 s**. Joint velocities met the stop criterion at **20.270 s**. At **28.672 s**, the operator resumed from another hand position and later released the block in the target area.

## Reproduce the results

Run these commands from the repository root with Python 3.8 or later. The analysis uses the standard library and the included CSV archive. It runs without a camera, Docker, ROS or Unreal Engine.

```bash
python3 recorder/report.py examples/trials.zip
python3 examples/compare_pinch.py
python3 -m unittest discover -v
```

The [trial archive](examples/trials.zip) contains eight recorded simulations from December 16, 2026, collected before the gripper change described below. The commands recompute the metrics from observations.

| Question | Observed result |
|---|---|
| Did the operator deliver the block? | 5 of 5 attempts reached the target. Four required a single lift. |
| Did the gripper jump when tracking resumed? | Displacement over the first 300 ms was at most 0.5 mm in three occlusion trials. |
| How long did the arm take to stop? | 13 stops, median 0.678 s, range 0.565–0.814 s. |

These measurements use the Gazebo clock. They exclude camera capture, hand inference and network latency. The sample is small and all trials used a simulated arm. Physical robot performance remains untested.

## Investigating a dropped block

In `carry2`, the operator dropped the block twice despite keeping their fingers pinched. For one or two frames, the distance between thumb and index finger, normalized by hand size, crossed the open threshold of 0.5. The original controller opened the gripper on the first such frame.

The [gripper decision logic](teleop/pinch.py) now requires three consecutive open-hand frames. A missing hand resets the count. [Replaying the recorded inputs](examples/compare_pinch.py) isolated the trade-off between rejecting brief spikes and delaying intended actions.

| Required frames | Open commands | Extra delay for accepted openings |
|---|---:|---:|
| 1 | 8 | 0 ms |
| 2 | 4 | 32–48 ms |
| **3** | **3** | **64–79 ms** |
| 4 | 3 | 95–112 ms |
| 5 | 3 | 127–144 ms |

Three was the shortest window that suppressed all five spikes on this input. [Regression tests](tests/test_pinch.py) check the command times. In separate Gazebo reruns, the original controller achieved an initial grasp in 2 of 6 runs and dropped both blocks during a spike. The revised controller achieved an initial grasp in 5 of 9 runs, with no spike-related drops among those five. In the remaining runs, contact with the descending fingers moved the block before grasping. Contact variation limits what these counts establish about overall grasp accuracy.

## How the system works

| Component | Responsibility |
|---|---|
| [MediaPipe tracker](tracker/hand_tracker.py) and [UDP bridge](teleop/protocol.py) | Capture hand position and gestures on Windows. Validate packets and reject duplicates before forwarding them to ROS 2. |
| [Control state machine](teleop/control.py) | Convert relative hand displacement into velocity commands at 50 Hz. Stop after more than 200 ms without valid input or a position jump exceeding 15% of the image width. |
| [Simulation](sim) and [console](console/service.py) | Drive the Panda through MoveIt Servo and Gazebo, coordinate jobs, cancel work and restore initial poses before reruns. |
| [Recorder](recorder/recorder.py) and [comparison](recorder/compare.py) | Record ROS topics to MCAP, export synchronized observations and locate the first differing input or event. Only matched, confirmed stops contribute to paired timing statistics. |
| [Unreal C++ viewer](unreal/HandRelayReplay/Source/HandRelayReplay) | Display the recorded arm, block and control events on one timeline. The ROS rerun executes the current controller, while the viewer shows the recorded outcome. |

One integration run captured 31 of 35 inputs. The controller had already resumed by 0.060 s, yet the recording started receiving hand frames at 0.165 s. Checking the receiving side alone still left one trial with all inputs but only three of the five control events. The recorder now checks its own subscriptions and asks the bridge and controller to confirm their reader connections before reporting readiness. An automated rerun starts its input player after the recorder, so it skips this wait to avoid a circular dependency. The integration test compares the content and order of all 35 frames. The version that checked both sides passed [five consecutive integration runs](docs/architecture.md#손-조종-기록의-시작-조건). The sample is too small to estimate a production failure rate.

The [stop detector](recorder/measure_stop.py) requires all seven arm joints to remain below 0.01 rad/s in absolute speed for 500 ms. It reports the start of that interval. A gap longer than 50 ms breaks the interval. If the measurement cannot be confirmed, the result stays empty and the diagnostic explains what was observed. This keeps missing data out of the timing distribution.

## Run a deeper check

**Offline checks.** With Git, Bash, Node.js and Python installed, run `./scripts/check.sh` to check the repository, syntax, tests and example calculations.

**Headless ROS integration.** Build the local Docker image once, then run the isolated simulation. It moves a block, feeds UDP packets through the real bridge, records the resulting ROS messages and reruns the accepted input. Each run checks 35 accepted inputs and five original events. The simulator uses synthetic hand motion.

```bash
docker build -f docker/Dockerfile -t handrelay-sim .
./scripts/check-sim.sh --repeat 3 --save-failures
```

The batch reports failure if any run fails. With failure capture enabled, a failed Python check saves the available CSVs and error text under `log/sim-*/`. The optional joint trace maps each original joint message to its exported row. An empty row reference indicates a missing transform. [The integration guide](examples/README.md#간헐적인-실패-재현) explains how to inspect the files.

**Unreal replay.** On Windows, install Unreal Engine 5.8 and the Visual Studio 2022 C++ game development tools. From the repository root in PowerShell, extract the [replay archive](examples/replay.zip).

```powershell
Expand-Archive -LiteralPath .\examples\replay.zip -DestinationPath .\examples\replay
```

Open `unreal/HandRelayReplay/HandRelayReplay.uproject`, build the modules and press Play. On a clean checkout the viewer selects the example automatically. Select the first red stop marker and compare its timestamps with the demo above.

## Further reading and terms

The detailed guides are in Korean. They cover [architecture](docs/architecture.md), [setup and controls](docs/operation.md), [experiments](docs/experiments.md) and [Unreal playback](docs/unreal.md).

The original code, documentation and data are provided for portfolio review. No open-source license has been granted for this work. See [usage terms and third-party attribution](NOTICE.md) and the [Panda asset notice](unreal/HandRelayReplay/Content/Panda/NOTICE.txt).
