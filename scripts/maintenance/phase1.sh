#!/bin/bash
# Phase 1 Database Cleanup - Shell wrapper for Railway
set -e

echo "======================================================================="
echo "PHASE 1: DATABASE CLEANUP"
echo "======================================================================="

# Run the Python script using the current Python environment
python3 scripts/maintenance/run_phase1_local.py
