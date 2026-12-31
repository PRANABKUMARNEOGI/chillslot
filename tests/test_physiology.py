from chillslot.physiology import PatientConstraints, compute_thermal_buffer


def test_raynauds_and_oxaliplatin_extend_buffer_hold():
    base = compute_thermal_buffer(
        apparent_temp_c=-9.0,
        outdoor_seconds=95,
        wind_exposure_score=1.1,
        door_pull_strain=2.5,
        damp_cold_flag=True,
        constraints=PatientConstraints(access_type="port_chest", raynauds=False, oxaliplatin=False),
    )
    high = compute_thermal_buffer(
        apparent_temp_c=-9.0,
        outdoor_seconds=95,
        wind_exposure_score=1.1,
        door_pull_strain=2.5,
        damp_cold_flag=True,
        constraints=PatientConstraints(access_type="port_chest", raynauds=True, oxaliplatin=True),
    )
    assert high.recommended_hold_min > base.recommended_hold_min
    assert high.cold_load_index > base.cold_load_index
    assert high.curve[-1]["readiness"] >= 0.86


def test_port_chest_weighs_door_pull_more_than_standard_iv():
    port = compute_thermal_buffer(
        apparent_temp_c=-4.0,
        outdoor_seconds=45,
        wind_exposure_score=0.5,
        door_pull_strain=4.0,
        damp_cold_flag=False,
        constraints=PatientConstraints(access_type="port_chest"),
    )
    piv = compute_thermal_buffer(
        apparent_temp_c=-4.0,
        outdoor_seconds=45,
        wind_exposure_score=0.5,
        door_pull_strain=4.0,
        damp_cold_flag=False,
        constraints=PatientConstraints(access_type="piv_standard"),
    )
    assert port.door_tug_score > piv.door_tug_score


def test_calibration_offset_shifts_hold_safely():
    uncal = compute_thermal_buffer(-6.0, 60, 0.5, 1.0, False, PatientConstraints("piv_fragile", calibrated_offset_min=0.0))
    cal = compute_thermal_buffer(-6.0, 60, 0.5, 1.0, False, PatientConstraints("piv_fragile", calibrated_offset_min=4.0))
    assert cal.recommended_hold_min == min(28, uncal.base_hold_min + 4)
