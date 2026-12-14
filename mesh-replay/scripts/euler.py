def simulate_cylinder(grid_file, output, p):
    """Small serial Euler handoff. The mesh and its BC families were checked before this call."""
    from adflow import ADFLOW
    from baseclasses import AeroProblem
    from mpi4py import MPI
    if p["overset"] or p["case"] != "cylinder" or p["backend"] != "mach":
        raise ValueError("Expected a single body-fitted MACH cylinder")
    diameter = 2.*p["radius"]
    problem = AeroProblem(name="cylinder", mach=0.2, altitude=0., alpha=0.,
                          areaRef=diameter**2, chordRef=diameter, evalFuncs=["cl", "cd"])
    output.mkdir(parents=True)
    options = dict(gridFile=str(grid_file), outputDirectory=str(output),
                   equationType="Euler", liftIndex=2, MGCycle="sg", nCycles=500,
                   L2Convergence=1.e-8, useANKSolver=True, useNKSolver=True,
                   monitorvariables=["resrho", "cl", "cd"],
                   writeSurfaceSolution=True, writeVolumeSolution=True)
    solver = ADFLOW(options=options, comm=MPI.COMM_SELF)
    solver(problem)
    if problem.fatalFail or problem.solveFailed:
        raise RuntimeError("ADflow reported an unsuccessful solve. Inspect the residual history.")
    funcs = {}
    solver.evalFunctions(problem, funcs)
    values = {k: float(funcs["cylinder_" + k]) for k in ("cl", "cd")}
    initial, start, final = map(float, solver.getResNorms())
    if not np.isfinite([initial, start, final, *values.values()]).all():
        raise RuntimeError("Nonfinite residual or coefficient")
    if initial <= 0 or final < 0 or final/initial > options["L2Convergence"]:
        raise RuntimeError("Solver did not meet the requested relative residual. Inspect the run log.")
    summary = dict(equation="Euler", mach=0.2, alpha_deg=0., reference_area_m2=diameter**2,
                   grid_sha256=sha(grid_file), relative_residual=final/initial, **values)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print("ADflow completed", output / "summary.json")
