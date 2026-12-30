"""Make every module folder importable, as the scripts do with sys.path."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for folder in ("m01_data_acquisition", "m02_data_pipeline", "m03_physics_model", "m04_digital_twin_core",
               "m05_health_monitoring", "m06_fault_diagnosis", "m07_prognostics_rul", "m08_mission_reliability",
               "m09_telemetry", "m10_gcs_dashboard", "integration"):
    sys.path.insert(0, os.path.join(ROOT, folder))
