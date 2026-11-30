# Research references and implementation choices

These sources improve the experimental method. None establishes that our particular BTC strategies, allocation caps or costs will make money.

## Wellman, Tuyls & Greenwald (2025)

[Empirical Game-Theoretic Analysis: A Survey, JAIR 82, 1017–1076](https://mlanthology.org/jair/2025/wellman2025jair-empirical/) · [Full paper](https://www.jair.org/index.php/jair/article/download/16146/27139)

The survey organizes game analysis around an explicitly restricted strategy space and empirical payoff estimates. It discusses deviation incentives and uncertainty in sampled games. We implement paired payoff tables, fixed-opponent deviations, restricted equilibrium/regret checks and resampling of whole window games. We retain the candidate population when assessing resampled regret. Our quarter-block bootstrap is a project design choice, not a theorem from the survey; nonstationarity and the small sample limit interpretation. We do not claim an equilibrium against all possible trading algorithms.

## Cachon & Lariviere (1999)

[An Equilibrium Analysis of Linear, Proportional and Uniform Allocation of Scarce Capacity, IIE Transactions 31, 835–849](https://www.gerard-cachon.com/_files/ugd/f47233_1c100f15d09e45369a4d1260f85179d7.pdf) · [Author bibliography](https://www.gerard-cachon.com/research)

The allocation reference motivates making the mechanism itself an experimental variable and inspecting incentives to increase requests. The requested IIE PDF is scanned; the precise uniform-rationing definition was cross-checked in the authors' accessible companion paper, [Capacity Choice and Allocation: Strategic Behavior and Supply Chain Performance, Management Science 45(8), 1091–1108](https://faculty.wharton.upenn.edu/wp-content/uploads/2012/04/Cachon_lariviere_ms_capalloc.pdf), especially its uniform-allocation discussion.

We implement proportional rationing and common-water-level uniform rationing, plus matched half/full request deviations. Supply-chain truthfulness results depend on preference and demand assumptions that our trading model does not establish. We therefore make no claim that uniform rationing makes these traders honest or maximizes their profits.

## Hofbauer & Sigmund (1998)

[Evolutionary Games and Population Dynamics, Cambridge University Press](https://www.cambridge.org/core/books/evolutionary-games-and-population-dynamics/A8D94EBE6A16837E7CB3CED24E1948F8)

The publisher's contents identify replicator dynamics as a central treatment. We use the standard continuous replicator equation to connect relative payoffs to population shares. Our implementation adds finite-game support enumeration, local Jacobian/invasion checks and trajectories from multiple initial populations. Known hawk-dove, coordination and rock-paper-scissors games validate stable mixtures, unstable mixtures and neutral oscillations. Publisher information was accessible; we do not claim a complete reading of the paid book. Numerical convergence, equilibrium and evolutionary stability are distinct concepts, and we do not label every stationary point stable.

## Farmer (2002)

[Market Force, Ecology and Evolution, Industrial and Corporate Change 11(5), 895–953](https://www.inet.ox.ac.uk/publications/market-force-ecology-and-evolution) · [Author-hosted paper](https://oms-inet.files.svdcdn.com/production/files/marketforce.pdf?dm=1553075505)

Farmer's market-ecology approach links strategy populations, capital and profitability, with interactions changing which strategies prosper. This motivates population-share traces and checking games by market regime rather than assuming one historical average governs all periods. Our agents interact through their shared capital pool while Coinbase prices remain external. We do not reproduce Farmer's endogenous price mechanism, identify "big players," or show that our agents change the market. Population frequency and allocated capital are reported separately.

## Public data and numerical implementation

[Coinbase public product book](https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/public/get-public-product-book) supplies observed bid/ask quotes for the paper pilot. Quote timestamps and actual receipt times are retained. Top-of-book observation does not establish executable liquidity for the modeled size.

[SciPy solve_ivp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html) supplies adaptive ODE integration; [SciPy linprog](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linprog.html) finds representative feasible equilibria for singular supports. Versions are frozen in `uv.lock`. Numerical tolerances, time scaling and finite-horizon caveats are recorded in code and protocol.
