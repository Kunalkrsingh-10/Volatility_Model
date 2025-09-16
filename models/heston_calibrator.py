
# import numpy as np
# import QuantLib as ql
# from scipy.optimize import differential_evolution, minimize
# from datetime import date, datetime
# import logging
# from typing import Dict, List, Tuple, Optional, Union
# import warnings
# import pandas as pd

# # Configure logging
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logger = logging.getLogger('HestonCalibrator')

# class HestonCalibrator:
#     """
#     Performance-optimized Heston model calibrator for live trading.
#     Features caching, smart recalibration, and robust error handling.
#     """

#     def __init__(self, r: float = 0.05, dividend: float = 0.0):
#         """
#         Initialize the Heston calibrator.

#         Args:
#             r: Risk-free interest rate (annualized)
#             dividend: Dividend yield of the underlying asset (annualized)
#         """
#         self.calibrated_params = {}
#         self.default_r = r
#         self.default_dividend = dividend
#         # Cache for QuantLib objects to avoid recreation
#         self._day_count = ql.Actual365Fixed()
#         self._today = ql.Date.todaysDate()
#         self._engine_cache = {}
#         self._last_calibration_time = {}
#         self._last_spot = {}

#     def calibrate(self, options_df, spot_price: float, r: Optional[float] = None, 
#                   dividend: Optional[float] = None, force_recalibrate: bool = False) -> Dict:
#         """
#         Calibrate Heston parameters to market option prices for multiple expiries.
#         Optimized for live data with smart caching and incremental updates.
#         """
#         # Use provided rates or fall back to defaults
#         cal_r = r if r is not None else self.default_r
#         cal_dividend = dividend if dividend is not None else self.default_dividend
        
#         results = {}
        
#         # Ensure expiry is datetime.date
#         if not isinstance(options_df['expiry'].iloc[0], date):
#             options_df['expiry'] = pd.to_datetime(options_df['expiry']).dt.date
        
#         expiries = sorted(options_df['expiry'].unique())
#         current_time = datetime.now()
        
#         for expiry in expiries:
#             cache_key = f"{expiry}_{cal_r}_{cal_dividend}"
            
#             # Check if we need to recalibrate
#             should_recalibrate = (
#                 force_recalibrate or
#                 cache_key not in self.calibrated_params or
#                 self._should_recalibrate(expiry, current_time, spot_price)
#             )
            
#             if not should_recalibrate:
#                 results[expiry] = self.calibrated_params[cache_key]
#                 continue
            
#             logger.info(f"Calibrating Heston model for expiry: {expiry}")
            
#             # Filter and prepare data for this expiry
#             expiry_mask = options_df['expiry'] == expiry
#             e_df = options_df[expiry_mask].dropna(subset=['strike', 'ltp'])
            
#             if len(e_df) < 5:  # Need sufficient data points
#                 logger.warning(f"Insufficient data for expiry {expiry}: {len(e_df)} points")
#                 results[expiry] = {
#                     'params': None,
#                     'error': f'Insufficient data: {len(e_df)} points',
#                     'success': False,
#                     'calibration_time': current_time
#                 }
#                 continue
            
#             strikes = e_df['strike'].values
#             market_prices = e_df['ltp'].values
            
#             # Filter out obviously bad data
#             valid_mask = (market_prices > 0.1) & (strikes > 0)
#             strikes = strikes[valid_mask]
#             market_prices = market_prices[valid_mask]
            
#             if len(strikes) < 5:
#                 logger.warning(f"Insufficient valid data for expiry {expiry}")
#                 continue
            
#             # Calculate time to expiry
#             T = self._calculate_time_to_expiry(expiry)
            
#             # Perform calibration
#             expiry_result = self._calibrate_single_expiry(
#                 spot_price, strikes, market_prices, T, cal_r, cal_dividend
#             )
            
#             expiry_result['calibration_time'] = current_time
#             results[expiry] = expiry_result
#             self.calibrated_params[cache_key] = expiry_result
#             self._last_calibration_time[expiry] = current_time
#             self._last_spot[expiry] = spot_price
        
#         return results

#     def _should_recalibrate(self, expiry: date, current_time: datetime, spot_price: float) -> bool:
#         """Determine if recalibration is needed based on time and spot movement."""
#         last_time = self._last_calibration_time.get(expiry)
#         last_spot = self._last_spot.get(expiry)
        
#         if last_time is None or last_spot is None:
#             return True
        
#         # Time-based recalibration (10 minutes for live trading)
#         time_diff = (current_time - last_time).total_seconds() / 60
#         if time_diff >= 10:
#             return True
        
#         # Spot-based recalibration (if spot moves > 1%)
#         spot_change = abs(spot_price - last_spot) / last_spot
#         if spot_change > 0.01:
#             return True
        
#         return False

#     def _calibrate_single_expiry(self, spot: float, strikes: np.ndarray, 
#                                 market_prices: np.ndarray, T: float, 
#                                 r: float, dividend: float) -> Dict:
#         """
#         Calibrate Heston parameters for a single expiry using optimized approach.
#         """
#         # Smart initial parameter estimation based on market data
#         x0 = self._estimate_initial_params(spot, strikes, market_prices, T)
        
#         # Parameter bounds [kappa, theta, sigma, rho, v0]
#         bounds = [
#             (0.1, 5.0),      # kappa: mean reversion speed
#             (0.01, 0.5),     # theta: long-term variance
#             (0.1, 1.0),      # sigma: vol of vol
#             (-0.8, 0.8),     # rho: correlation
#             (0.01, 0.5)      # v0: initial variance
#         ]
        
#         def objective(params):
#             """Optimized objective function with error handling."""
#             try:
#                 kappa, theta, sigma, rho, v0 = self._clamp_params(params)
                
#                 # Quick sanity check
#                 if not self._validate_params(kappa, theta, sigma, rho, v0):
#                     return 1e8
                
#                 total_error = 0.0
#                 valid_points = 0
                
#                 # Vectorized approach where possible
#                 for i, (K, market_price) in enumerate(zip(strikes, market_prices)):
#                     model_price = self.heston_price(spot, K, T, kappa, theta, sigma, rho, v0, r, dividend)
                    
#                     if model_price is not None and not np.isnan(model_price) and model_price > 0:
#                         # Use relative error to handle different price scales
#                         rel_error = ((model_price - market_price) / market_price) ** 2
#                         total_error += rel_error
#                         valid_points += 1
#                     else:
#                         total_error += 10.0  # Penalty for failed calculations
                
#                 if valid_points == 0:
#                     return 1e8
                
#                 return total_error / valid_points
                
#             except Exception as e:
#                 logger.debug(f"Objective function error: {e}")
#                 return 1e8
        
#         try:
#             # Two-stage optimization for better results
#             # Stage 1: Global search with differential evolution
#             global_result = differential_evolution(
#                 objective, bounds,
#                 strategy='best1bin',
#                 maxiter=15,  # Reduced for live trading
#                 popsize=8,   # Reduced for speed
#                 tol=1e-3,
#                 polish=False,
#                 seed=42,
#                 workers=1    # Single thread for consistency
#             )
            
#             if not global_result.success:
#                 logger.warning("Global optimization failed")
#                 return self._create_failed_result("Global optimization failed")
            
#             # Stage 2: Local refinement
#             local_result = minimize(
#                 objective, global_result.x,
#                 method='L-BFGS-B',
#                 bounds=bounds,
#                 options={'ftol': 1e-6, 'maxiter': 50}
#             )
            
#             if local_result.success and local_result.fun < 1.0:  # Reasonable error threshold
#                 final_params = self._clamp_params(local_result.x)
                
#                 logger.info(f"Heston calibration successful. MSE: {local_result.fun:.6f}")
#                 logger.info(f"Params: κ={final_params[0]:.4f}, θ={final_params[1]:.4f}, "
#                            f"σ={final_params[2]:.4f}, ρ={final_params[3]:.4f}, v0={final_params[4]:.4f}")
                
#                 return {
#                     'params': final_params,
#                     'mse': local_result.fun,
#                     'success': True,
#                     'n_points': len(strikes)
#                 }
#             else:
#                 error_msg = f"Local optimization failed or poor fit: {local_result.fun}"
#                 logger.warning(error_msg)
#                 return self._create_failed_result(error_msg)
                
#         except Exception as e:
#             error_msg = f"Calibration failed: {str(e)}"
#             logger.error(error_msg)
#             return self._create_failed_result(error_msg)

#     def _estimate_initial_params(self, spot: float, strikes: np.ndarray, 
#                                prices: np.ndarray, T: float) -> np.ndarray:
#         """Estimate reasonable initial parameters from market data."""
#         try:
#             # Estimate initial variance from ATM price
#             atm_idx = np.argmin(np.abs(strikes - spot))
#             atm_price = prices[atm_idx]
            
#             # Rough IV estimation for initial v0
#             from utils.option_utils import black_scholes_iv
#             atm_iv = black_scholes_iv(spot, strikes[atm_idx], T, atm_price, 
#                                     self.default_r, self.default_dividend, "call")
            
#             if not np.isnan(atm_iv):
#                 v0_est = atm_iv ** 2
#             else:
#                 v0_est = 0.04  # 20% vol squared
            
#             # Conservative initial guess
#             kappa_est = 1.0      # Mean reversion speed
#             theta_est = v0_est   # Long-term variance = current variance
#             sigma_est = 0.3      # Vol of vol
#             rho_est = -0.5       # Typically negative correlation
            
#             return np.array([kappa_est, theta_est, sigma_est, rho_est, v0_est])
            
#         except Exception:
#             # Fallback to market-typical parameters
#             return np.array([1.0, 0.04, 0.3, -0.5, 0.04])

#     def _validate_params(self, kappa: float, theta: float, sigma: float, 
#                         rho: float, v0: float) -> bool:
#         """Validate Heston parameters satisfy theoretical constraints."""
#         # Feller condition: 2*kappa*theta > sigma^2
#         feller_condition = 2 * kappa * theta >= sigma ** 2
        
#         # Basic bounds
#         basic_bounds = (
#             kappa > 0 and theta > 0 and sigma > 0 and 
#             -1 < rho < 1 and v0 > 0
#         )
        
#         return feller_condition and basic_bounds

#     def _create_failed_result(self, error_msg: str) -> Dict:
#         """Create standardized failed calibration result."""
#         return {
#             'params': None,
#             'error': error_msg,
#             'success': False,
#             'mse': np.inf
#         }

#     def heston_price(self, S: float, K: float, T: float, kappa: float, theta: float, 
#                     sigma: float, rho: float, v0: float, r: Optional[float] = None, 
#                     dividend: Optional[float] = None) -> Optional[float]:
#         """
#         Calculate Heston model price using QuantLib with caching optimization.
#         """
#         if T <= 0:
#             return max(S - K, 0)
        
#         cal_r = r if r is not None else self.default_r
#         cal_dividend = dividend if dividend is not None else self.default_dividend
        
#         # Clamp parameters
#         kappa, theta, sigma, rho, v0 = self._clamp_params((kappa, theta, sigma, rho, v0))
        
#         try:
#             # Create market data handles
#             spot_handle = ql.QuoteHandle(ql.SimpleQuote(float(S)))
#             flat_ts = ql.YieldTermStructureHandle(
#                 ql.FlatForward(self._today, cal_r, self._day_count)
#             )
#             div_ts = ql.YieldTermStructureHandle(
#                 ql.FlatForward(self._today, cal_dividend, self._day_count)
#             )
            
#             # Create Heston process and model
#             process = ql.HestonProcess(flat_ts, div_ts, spot_handle, v0, kappa, theta, sigma, rho)
#             model = ql.HestonModel(process)
#             engine = ql.AnalyticHestonEngine(model)
            
#             # Create option
#             expiry_date = self._today + int(round(T * 365))
#             payoff = ql.PlainVanillaPayoff(ql.Option.Call, float(K))
#             exercise = ql.EuropeanExercise(expiry_date)
#             option = ql.EuropeanOption(payoff, exercise)
#             option.setPricingEngine(engine)
            
#             price = option.NPV()
            
#             # Sanity checks
#             if price <= 0 or np.isnan(price) or np.isinf(price):
#                 return max(S * np.exp(-cal_dividend * T) - K * np.exp(-cal_r * T), 0)
            
#             return float(price)
            
#         except Exception as e:
#             logger.debug(f"Heston pricing failed for S={S}, K={K}, T={T}: {e}")
#             return None

#     def _calculate_time_to_expiry(self, expiry_date: date) -> float:
#         """Calculate time to expiry with minimum threshold."""
#         today = date.today()
#         days_to_expiry = (expiry_date - today).days
#         return max(1e-4, days_to_expiry / 365.0)

#     def _clamp_params(self, params: Tuple) -> Tuple:
#         """Safely clamp parameters within reasonable bounds."""
#         kappa, theta, sigma, rho, v0 = params
        
#         return (
#             max(0.01, min(10.0, float(kappa))),
#             max(1e-4, min(1.0, float(theta))),
#             max(1e-4, min(2.0, float(sigma))),
#             max(-0.99, min(0.99, float(rho))),
#             max(1e-4, min(1.0, float(v0)))
#         )

#     def get_parameters(self, expiry: date, r: float = None, dividend: float = None) -> Optional[Tuple]:
#         """Get calibrated parameters for specific expiry."""
#         cal_r = r if r is not None else self.default_r
#         cal_dividend = dividend if dividend is not None else self.default_dividend
#         cache_key = f"{expiry}_{cal_r}_{cal_dividend}"
        
#         result = self.calibrated_params.get(cache_key)
#         if result and result.get('success'):
#             return result['params']
#         return None

#     def get_calibration_quality(self, expiry: date) -> str:
#         """Get quality assessment of calibration."""
#         result = self.calibrated_params.get(expiry)
#         if not result or not result.get('success'):
#             return "Failed"
        
#         mse = result.get('mse', np.inf)
#         if mse < 0.01:
#             return "Excellent"
#         elif mse < 0.05:
#             return "Good"
#         elif mse < 0.1:
#             return "Fair"
#         else:
#             return "Poor"

#     def clear_cache(self):
#         """Clear calibration cache (useful for memory management)."""
#         self.calibrated_params.clear()
#         self._engine_cache.clear()
#         self._last_calibration_time.clear()
#         self._last_spot.clear() 


# models/heston_calibrator.py
# models/heston_calibrator.py
import numpy as np
import pandas as pd
import logging
from datetime import datetime, date
from typing import Dict, Optional, Tuple
from scipy.optimize import differential_evolution, minimize
import warnings

# Try to import QuantLib for production-quality Heston pricer; fallback to simple BS-proxy if missing.
try:
    import QuantLib as ql
    _HAS_QL = True
except Exception:
    _HAS_QL = False

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("HestonCalibrator")


class HestonCalibrator:
    """
    Heston calibrator compatible with the app.py usage.

    Usage:
      h = HestonCalibrator(r=0.05, dividend=0.0)
      results = h.calibrate(options_df, spot, r=0.05, dividend=0.0)
      params = results.get(expiry_date, {}).get('params')
    """

    def __init__(self, r: float = 0.05, dividend: float = 0.0):
        self.default_r = float(r)
        self.default_dividend = float(dividend)
        self.calibrated_params: Dict[str, Dict] = {}   # keyed by cache_key string (expiry_r_q)
        # QuantLib cached objects
        if _HAS_QL:
            self._day_count = ql.Actual365Fixed()
            self._today = ql.Date.todaysDate()
        # keep track of last calibrations
        self._last_calibration_time: Dict[date, datetime] = {}
        self._last_spot: Dict[date, float] = {}

    # -------------------------
    # Public calibration API
    # -------------------------
    def calibrate(self,
                  options_df: pd.DataFrame,
                  spot_price: float,
                  r: Optional[float] = None,
                  dividend: Optional[float] = None,
                  valuation_date: Optional[date] = None,
                  force_recalibrate: bool = False
                  ) -> Dict[date, Dict]:
        """
        Calibrate Heston per expiry.

        options_df: DataFrame containing at least ['strike', 'expiry'] and a price column ('price'|'ltp'|'option_price').
                    'expiry' may be datetime/date/string parseable by pd.to_datetime.
        spot_price: current spot
        r, dividend: optional overrides
        valuation_date: date object to compute T; if None uses today's date
        Returns:
            dict keyed by expiry (datetime.date) -> { 'params': (kappa,theta,sigma,rho,v0) or None, 'mse', 'success', 'error', 'calibration_time'}
        """
        cal_r = self.default_r if r is None else float(r)
        cal_q = self.default_dividend if dividend is None else float(dividend)
        valuation_date = valuation_date if valuation_date is not None else datetime.today().date()

        results: Dict[date, Dict] = {}

        if options_df is None or options_df.empty:
            logger.warning("Empty options_df passed to HestonCalibrator.calibrate()")
            return results

        # Normalize columns: accept price, ltp, option_price
        df = options_df.copy()
        if 'price' in df.columns:
            df['option_price'] = df['price']
        elif 'ltp' in df.columns:
            df['option_price'] = df['ltp']
        elif 'option_price' not in df.columns:
            logger.error("No price column found in options_df (need 'price' or 'ltp' or 'option_price').")
            return results

        # Ensure expiry is datetime.date
        try:
            df['expiry'] = pd.to_datetime(df['expiry']).dt.date
        except Exception as e:
            logger.error(f"Failed to parse expiry column: {e}")
            return results

        expiries = sorted(df['expiry'].dropna().unique())
        now = datetime.now()

        for exp in expiries:
            cache_key = f"{exp}_{cal_r}_{cal_q}"
            # smart caching: skip if exists and not forced
            if (not force_recalibrate) and (cache_key in self.calibrated_params):
                results[exp] = self.calibrated_params[cache_key]
                continue

            df_exp = df[df['expiry'] == exp].copy()
            if df_exp.empty:
                results[exp] = {'params': None, 'mse': np.inf, 'success': False, 'error': 'no data', 'calibration_time': now}
                continue

            # Prepare strikes and market prices - use latest price per strike & option_type
            # If both CE/PE present, prefer the call price for calibration or use mid-market logic if you prefer.
            # Here we simply take unique strikes and take last option_price for calls whenever available else puts.
            # We'll create a small table of (strike, option_price, T)
            try:
                strikes = np.asarray(sorted(df_exp['strike'].dropna().unique()), dtype=float)
            except Exception as e:
                logger.warning(f"Bad strike values for expiry {exp}: {e}")
                results[exp] = {'params': None, 'mse': np.inf, 'success': False, 'error': 'bad strikes', 'calibration_time': now}
                continue

            # Build market data rows: prefer CE then PE then any
            market_rows = []
            for K in strikes:
                row_subset = df_exp[df_exp['strike'] == K]
                # prefer option_type == CE if available
                if 'option_type' in row_subset.columns:
                    ce_rows = row_subset[row_subset['option_type'].str.upper() == 'CE']
                    if not ce_rows.empty:
                        price_val = float(ce_rows['option_price'].iloc[-1])
                    else:
                        price_val = float(row_subset['option_price'].iloc[-1])
                else:
                    price_val = float(row_subset['option_price'].iloc[-1])
                # skip non-positive prices
                if price_val <= 0 or np.isnan(price_val):
                    continue
                market_rows.append((K, price_val))

            if len(market_rows) < 5:
                logger.warning(f"Insufficient market points for expiry {exp} (found {len(market_rows)}). Need at least 5.")
                results[exp] = {'params': None, 'mse': np.inf, 'success': False, 'error': 'insufficient points', 'calibration_time': now}
                continue

            K_arr = np.array([r[0] for r in market_rows], dtype=float)
            market_prices = np.array([r[1] for r in market_rows], dtype=float)

            # Time to expiry T (in years)
            T = max((exp - valuation_date).days, 0) / 365.0
            if T <= 0:
                logger.warning(f"Non-positive time-to-expiry for expiry {exp} (valuation_date={valuation_date}). Skipping.")
                results[exp] = {'params': None, 'mse': np.inf, 'success': False, 'error': 'non-positive T', 'calibration_time': now}
                continue

            # Calibration target function: minimize mean squared relative error of model price vs market price
            def objective(x):
                try:
                    kappa, theta, sigma, rho, v0 = self._clamp_params(x)
                    # compute model prices quickly (vectorize where possible)
                    model_prices = []
                    for K in K_arr:
                        mp = self.heston_price(spot_price, K, T, kappa, theta, sigma, rho, v0, r=cal_r, dividend=cal_q)
                        if mp is None or np.isnan(mp):
                            return 1e9
                        model_prices.append(mp)
                    model_prices = np.array(model_prices)
                    # relative squared error
                    rel_err = ((model_prices - market_prices) / np.maximum(market_prices, 1e-6)) ** 2
                    return float(np.mean(rel_err))
                except Exception as e:
                    logger.debug(f"Objective eval error for expiry {exp}: {e}")
                    return 1e9

            # initial guess and bounds
            x0 = np.array([1.0, 0.04, 0.3, -0.5, 0.04])
            bounds = [(0.01, 10.0), (1e-4, 1.0), (1e-4, 2.0), (-0.99, 0.99), (1e-6, 1.0)]

            # 2-stage optimization: differential evolution (fast) then local refine
            try:
                de_result = differential_evolution(objective, bounds, maxiter=12, popsize=8, tol=1e-3, polish=False, seed=42, workers=1)
                if de_result.success:
                    local = minimize(objective, de_result.x, bounds=bounds, method='L-BFGS-B', options={'ftol': 1e-6, 'maxiter': 80})
                else:
                    local = minimize(objective, x0, bounds=bounds, method='L-BFGS-B', options={'ftol': 1e-6, 'maxiter': 80})
            except Exception as e:
                logger.exception(f"Optimization failed for expiry {exp}: {e}")
                results[exp] = {'params': None, 'mse': np.inf, 'success': False, 'error': str(e), 'calibration_time': now}
                continue

            if local.success and local.fun < 1.0:
                final_params = self._clamp_params(local.x)
                entry = {
                    'params': tuple(final_params),
                    'mse': float(local.fun),
                    'success': True,
                    'error': None,
                    'calibration_time': datetime.now()
                }
                logger.info(f"Heston calibrated for {exp}: params={final_params}, mse={local.fun:.6g}")
            else:
                entry = {
                    'params': None,
                    'mse': float(local.fun) if hasattr(local, 'fun') else np.inf,
                    'success': False,
                    'error': 'optimization_failed_or_poor_fit',
                    'calibration_time': datetime.now()
                }
                logger.warning(f"Heston calibration poor/failed for {exp}: success={getattr(local, 'success', False)}, fun={getattr(local, 'fun', None)}")

            results[exp] = entry
            self.calibrated_params[cache_key] = entry
            self._last_calibration_time[exp] = datetime.now()
            self._last_spot[exp] = float(spot_price)

        return results

    # -------------------------
    # Heston pricing
    # -------------------------
    def heston_price(self, S: float, K: float, T: float,
                     kappa: float, theta: float, sigma: float, rho: float, v0: float,
                     r: Optional[float] = None, dividend: Optional[float] = None,
                     option_type: str = "call") -> Optional[float]:
        """
        Price European call/put under Heston. Uses QuantLib when available, else falls back to a Black-Scholes proxy
        using sqrt(v0) as effective vol (for pipeline/testing only).
        """
        cal_r = self.default_r if r is None else float(r)
        cal_q = self.default_dividend if dividend is None else float(dividend)

        # quick boundaries
        kappa, theta, sigma, rho, v0 = self._clamp_params((kappa, theta, sigma, rho, v0))

        # trivial early-exit
        if T <= 0:
            if option_type.lower().startswith('c'):
                return max(S - K, 0.0)
            else:
                return max(K - S, 0.0)

        if _HAS_QL:
            try:
                # Setup QuantLib environment
                today = ql.Date.todaysDate()
                day_count = ql.Actual365Fixed()
                spot_handle = ql.QuoteHandle(ql.SimpleQuote(float(S)))
                flat_ts = ql.YieldTermStructureHandle(ql.FlatForward(today, cal_r, day_count))
                div_ts = ql.YieldTermStructureHandle(ql.FlatForward(today, cal_q, day_count))

                process = ql.HestonProcess(flat_ts, div_ts, spot_handle, v0, kappa, theta, sigma, rho)
                model = ql.HestonModel(process)
                engine = ql.AnalyticHestonEngine(model)

                strike = float(K)
                expiry_date = today + int(round(T * 365))
                payoff = ql.PlainVanillaPayoff(ql.Option.Call if option_type.lower().startswith('c') else ql.Option.Put, strike)
                exercise = ql.EuropeanExercise(expiry_date)
                option = ql.EuropeanOption(payoff, exercise)
                option.setPricingEngine(engine)
                price = option.NPV()
                if not (np.isfinite(price) and price > 0):
                    # fallback to intrinsic/bs proxy
                    sigma_eff = np.sqrt(v0)
                    return self._bs_price(S, K, T, cal_r, cal_q, sigma_eff, option_type)
                return float(price)
            except Exception as e:
                logger.debug(f"QuantLib Heston pricing failed: {e}; falling back to BS-proxy.")
                sigma_eff = np.sqrt(v0)
                return self._bs_price(S, K, T, cal_r, cal_q, sigma_eff, option_type)
        else:
            # no QuantLib — return BS proxy (useful for pipeline tests)
            sigma_eff = np.sqrt(v0)
            return self._bs_price(S, K, T, cal_r, cal_q, sigma_eff, option_type)

    # -------------------------
    # Helpers
    # -------------------------
    def _bs_price(self, S, K, T, r, q, sigma, option_type="call"):
        """Black-Scholes price (call or put)."""
        from math import log, sqrt, exp
        from scipy.stats import norm
        if T <= 0:
            return max(S - K, 0.0) if option_type.lower().startswith('c') else max(K - S, 0.0)
        d1 = (np.log(S / K) + (r - q + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        d2 = d1 - sigma * np.sqrt(T)
        if option_type.lower().startswith('c'):
            return S * np.exp(-q * T) * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
        else:
            return K * np.exp(-r * T) * norm.cdf(-d2) - S * np.exp(-q * T) * norm.cdf(-d1)

    def _clamp_params(self, params):
        """Clamp and return valid params tuple (kappa, theta, sigma, rho, v0)."""
        kappa = max(1e-3, min(10.0, float(params[0])))
        theta = max(1e-6, min(1.0, float(params[1])))
        sigma = max(1e-6, min(2.0, float(params[2])))
        rho = max(-0.99, min(0.99, float(params[3])))
        v0 = max(1e-6, min(1.0, float(params[4])))
        return (kappa, theta, sigma, rho, v0)

    def get_parameters(self, expiry: date, r: Optional[float] = None, dividend: Optional[float] = None) -> Optional[Tuple]:
        """Return calibrated parameters tuple or None."""
        cal_r = self.default_r if r is None else float(r)
        cal_q = self.default_dividend if dividend is None else float(dividend)
        cache_key = f"{expiry}_{cal_r}_{cal_q}"
        entry = self.calibrated_params.get(cache_key)
        if entry and entry.get('success'):
            return entry.get('params')
        return None

    def clear_cache(self):
        self.calibrated_params.clear()
        self._last_calibration_time.clear()
        self._last_spot.clear()
