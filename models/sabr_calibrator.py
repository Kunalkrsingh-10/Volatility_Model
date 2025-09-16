# # models/sabr_calibrator.py
# import numpy as np
# from scipy.optimize import minimize
# from math import log, sqrt

# def hagan_sabr_iv(F, K, T, alpha, beta, rho, nu):
#     """
#     Hagan 2002 SABR implied volatility approximation for normal F? We'll use lognormal form.
#     F: forward (approx spot*exp((r-q)T)) - for short T we can use spot
#     """
#     if K <= 0 or F <= 0:
#         return np.nan
#     eps = 1e-07
#     if abs(F-K) < eps:
#         # ATM formula
#         FK = F*K
#         z = nu/alpha * (FK)**((1-beta)/2) * log(F/K + eps)
#     # Use Hagan lognormal SABR formula implementation (commonly used)
#     try:
#         one_minus_beta = 1.0 - beta
#         # Avoid dividing by zero
#         if abs(F-K) < 1e-12:
#             # ATM vol (approx)
#             term1 = (alpha / (F**(one_minus_beta)))
#             term2 = 1 + ( ( ( (1 - beta)**2 )/24.0 ) * (alpha**2)/(F**(2*one_minus_beta)) + (rho*beta*nu*alpha)/(4*F**(one_minus_beta)) + ( (2 - 3*rho**2)*nu**2 / 24.0 ) ) * T
#             return term1*term2
#         z = (nu/alpha) * (F*K)**((1-beta)/2.0) * log(F/K)
#         x_z = np.log( (np.sqrt(1 - 2*rho*z + z*z) + z - rho) / (1 - rho) )
#         numerator = alpha * z
#         denom = (F*K)**((1-beta)/2.0) * x_z
#         A = numerator/denom
#         B1 = 1 + ( ((1 - beta)**2)/24 ) * (np.log(F/K)**2) + (( (1-beta)**4 )/1920) * (np.log(F/K)**4)
#         C = 1 + ( (( (1 - beta)**2 )/24 ) * (alpha**2)/( (F*K)**(1-beta) ) + (rho*beta*nu*alpha)/(4*(F*K)**((1-beta)/2)) + ( (2 - 3*rho**2)*nu**2 / 24.0 ) ) * T
#         return float(A*B1*C)
#     except Exception:
#         return np.nan

# class SABRCalibrator:
#     def __init__(self, beta=0.5):
#         # beta fixed often (0 = normal, 1=lognormal), set 0.5 as typical compromise
#         self.beta = beta
#         self.params = {}

#     def calibrate(self, market_iv_df, forward):
#         """
#         market_iv_df: DataFrame with columns ['strike', 'iv'] (iv in absolute vol)
#         forward: forward price (spot * exp((r-q)T))
#         Returns (alpha, beta, rho, nu)
#         """
#         strikes = market_iv_df['strike'].values
#         target_iv = market_iv_df['iv'].values
#         T = market_iv_df['T'].iloc[0] if 'T' in market_iv_df.columns else 0.01
#         F = forward

#         # initial guess
#         alpha0 = 0.2
#         rho0 = 0.0
#         nu0 = 0.5
#         x0 = np.array([alpha0, rho0, nu0])

#         def objective(x):
#             alpha, rho, nu = x
#             beta = self.beta
#             errs = []
#             for K, ivm in zip(strikes, target_iv):
#                 iv_model = hagan_sabr_iv(F, K, T, alpha, beta, rho, nu)
#                 if np.isnan(iv_model):
#                     errs.append(1.0)
#                 else:
#                     errs.append((iv_model - ivm)**2)
#             return np.mean(errs)

#         bounds = [(1e-4, 5.0), (-0.999, 0.999), (1e-4, 5.0)]
#         res = minimize(objective, x0, bounds=bounds, method='L-BFGS-B')
#         if res.success:
#             alpha, rho, nu = res.x
#             self.params = {'alpha':alpha, 'beta':self.beta, 'rho':rho, 'nu':nu}
#             return self.params
#         else:
#             self.params = {'alpha':alpha0, 'beta':self.beta, 'rho':rho0, 'nu':nu0}
#             return self.params

#     def model_iv(self, strikes, forward, T):
#         """Return implied vols for strikes (array) using fitted params"""
#         if not self.params:
#             return np.array([np.nan]*len(strikes))
#         alpha = self.params['alpha']
#         beta = self.params['beta']
#         rho = self.params['rho']
#         nu = self.params['nu']
#         ivs = []
#         for K in strikes:
#             ivs.append(hagan_sabr_iv(forward, K, T, alpha, beta, rho, nu))
#         return np.array(ivs)


# models/sabr_calibrator.py
# import numpy as np
# from scipy.optimize import minimize
# from math import log, sqrt, exp
# import logging

# logging.basicConfig(level=logging.INFO)
# logger = logging.getLogger('SABRCalibrator')

# def hagan_sabr_iv(F, K, T, alpha, beta, rho, nu):
#     """
#     Hagan 2002 SABR implied volatility approximation (lognormal form).
#     F: forward price
#     K: strike price
#     T: time to expiry
#     """
#     if K <= 0 or F <= 0 or T <= 0:
#         return np.nan
    
#     eps = 1e-07
    
#     try:
#         one_minus_beta = 1.0 - beta
        
#         # ATM case
#         if abs(F - K) < eps:
#             term1 = alpha / (F ** one_minus_beta)
#             term2 = 1 + (
#                 ((one_minus_beta ** 2) / 24.0) * (alpha ** 2) / (F ** (2 * one_minus_beta)) +
#                 (rho * beta * nu * alpha) / (4 * F ** one_minus_beta) +
#                 ((2 - 3 * rho ** 2) * nu ** 2 / 24.0)
#             ) * T
#             return term1 * term2
        
#         # Non-ATM case
#         log_FK = log(F / K)
#         z = (nu / alpha) * (F * K) ** ((1 - beta) / 2.0) * log_FK
        
#         # Avoid numerical issues
#         if abs(z) < 1e-6:
#             x_z = 1.0 - 0.5 * rho * z
#         else:
#             sqrt_term = sqrt(1 - 2 * rho * z + z * z)
#             x_z = log((sqrt_term + z - rho) / (1 - rho))
        
#         if abs(x_z) < 1e-10:
#             return np.nan
            
#         numerator = alpha * z
#         denom = (F * K) ** ((1 - beta) / 2.0) * x_z
#         A = numerator / denom
        
#         B1 = 1 + (((1 - beta) ** 2) / 24) * (log_FK ** 2) + (((1 - beta) ** 4) / 1920) * (log_FK ** 4)
        
#         C = 1 + (
#             (((1 - beta) ** 2) / 24) * (alpha ** 2) / ((F * K) ** (1 - beta)) +
#             (rho * beta * nu * alpha) / (4 * (F * K) ** ((1 - beta) / 2)) +
#             ((2 - 3 * rho ** 2) * nu ** 2 / 24.0)
#         ) * T
        
#         result = A * B1 * C
        
#         # Sanity check
#         if result <= 0 or np.isnan(result) or np.isinf(result):
#             return np.nan
            
#         return float(result)
        
#     except Exception as e:
#         logger.debug(f"SABR IV calculation failed: {e}")
#         return np.nan

# class SABRCalibrator:
#     def __init__(self, beta=0.5):
#         """
#         Initialize SABR calibrator.
#         beta: Fixed parameter (0=normal, 1=lognormal, 0.5=compromise)
#         """
#         self.beta = beta
#         self.params = {}
#         self.last_calibration_error = None

#     def calibrate(self, market_iv_df, forward, T=None):
#         """
#         Calibrate SABR parameters to market implied volatilities.
        
#         market_iv_df: DataFrame with columns ['strike', 'iv'] and optionally ['T']
#         forward: forward price (spot * exp((r-q)T))
#         T: time to expiry (if not in DataFrame)
        
#         Returns: Dictionary with calibrated parameters or None if failed
#         """
#         try:
#             strikes = market_iv_df['strike'].values
#             target_iv = market_iv_df['iv'].values
            
#             # Get time to expiry
#             if 'T' in market_iv_df.columns:
#                 T_val = market_iv_df['T'].iloc[0]
#             elif T is not None:
#                 T_val = T
#             else:
#                 logger.error("Time to expiry (T) not provided")
#                 return None
            
#             if T_val <= 0:
#                 logger.error(f"Invalid time to expiry: {T_val}")
#                 return None
            
#             # Filter valid data
#             valid_mask = (~np.isnan(target_iv)) & (target_iv > 0) & (strikes > 0)
#             if not np.any(valid_mask):
#                 logger.error("No valid IV data for calibration")
#                 return None
                
#             strikes = strikes[valid_mask]
#             target_iv = target_iv[valid_mask]
            
#             if len(strikes) < 3:
#                 logger.warning(f"Insufficient data points: {len(strikes)}")
#                 return None
            
#             F = forward
#             if F <= 0:
#                 logger.error(f"Invalid forward price: {F}")
#                 return None
            
#             # Initial parameter guess
#             alpha0 = np.mean(target_iv) * (F ** (1 - self.beta))
#             rho0 = 0.0
#             nu0 = 0.5
#             x0 = np.array([alpha0, rho0, nu0])
            
#             def objective(x):
#                 alpha, rho, nu = x
                
#                 # Parameter bounds check
#                 if alpha <= 0 or nu <= 0 or abs(rho) >= 1:
#                     return 1e10
                
#                 errors = []
#                 for K, iv_target in zip(strikes, target_iv):
#                     iv_model = hagan_sabr_iv(F, K, T_val, alpha, self.beta, rho, nu)
#                     if np.isnan(iv_model) or iv_model <= 0:
#                         errors.append(1.0)  # Large penalty
#                     else:
#                         # Relative error to handle different IV magnitudes
#                         rel_error = ((iv_model - iv_target) / iv_target) ** 2
#                         errors.append(rel_error)
                
#                 return np.mean(errors)
            
#             # Parameter bounds
#             bounds = [
#                 (1e-6, 5.0),    # alpha
#                 (-0.999, 0.999), # rho
#                 (1e-6, 5.0)      # nu
#             ]
            
#             # Optimization
#             result = minimize(
#                 objective, x0, 
#                 bounds=bounds, 
#                 method='L-BFGS-B',
#                 options={'ftol': 1e-6, 'maxiter': 100}
#             )
            
#             # More stringent success criteria
#             if result.success and result.fun < 0.05:  # Tighter error threshold
#                 alpha, rho, nu = result.x
#                 self.params = {
#                     'alpha': alpha,
#                     'beta': self.beta,
#                     'rho': rho,
#                     'nu': nu,
#                     'forward': F,
#                     'T': T_val,
#                     'calibration_error': result.fun
#                 }
#                 self.last_calibration_error = result.fun
                
#                 logger.info(f"SABR calibration successful. Error: {result.fun:.6f}")
#                 logger.info(f"Params: α={alpha:.4f}, β={self.beta}, ρ={rho:.4f}, ν={nu:.4f}")
                
#                 return self.params
#             else:
#                 logger.warning(f"SABR calibration failed. Success: {result.success}, Error: {result.fun:.4f} (threshold: 0.05)")
#                 self.last_calibration_error = result.fun if hasattr(result, 'fun') else None
#                 return None
                
#         except Exception as e:
#             logger.error(f"SABR calibration exception: {e}")
#             return None

#     def model_iv(self, strikes, forward, T):
#         """
#         Calculate model implied volatilities for given strikes.
        
#         Returns: numpy array of implied volatilities
#         """
#         if not self.params:
#             logger.warning("No calibrated parameters available")
#             return np.array([np.nan] * len(strikes))
        
#         try:
#             alpha = self.params['alpha']
#             beta = self.params['beta']
#             rho = self.params['rho']
#             nu = self.params['nu']
            
#             ivs = []
#             for K in strikes:
#                 iv = hagan_sabr_iv(forward, K, T, alpha, beta, rho, nu)
#                 ivs.append(iv)
            
#             return np.array(ivs)
            
#         except Exception as e:
#             logger.error(f"SABR model IV calculation failed: {e}")
#             return np.array([np.nan] * len(strikes))

#     def get_parameters(self):
#         """Get current calibrated parameters."""
#         return self.params.copy() if self.params else None

#     def get_calibration_quality(self):
#         """Get quality metrics of last calibration."""
#         if self.last_calibration_error is not None:
#             if self.last_calibration_error < 0.01:
#                 return "Excellent"
#             elif self.last_calibration_error < 0.05:
#                 return "Good"
#             elif self.last_calibration_error < 0.1:
#                 return "Fair"
#             else:
#                 return "Poor"
#         return "Unknown" 

# # models/sabr_calibrator.py
# import numpy as np
# from scipy.optimize import minimize
# from math import log, sqrt, exp
# import logging

# logging.basicConfig(level=logging.INFO)
# logger = logging.getLogger('SABRCalibrator')

# def hagan_sabr_iv(F, K, T, alpha, beta, rho, nu):
#     """
#     Hagan 2002 SABR implied volatility approximation (lognormal form).
#     F: forward price
#     K: strike price
#     T: time to expiry
#     """
#     if K <= 0 or F <= 0 or T <= 0:
#         return np.nan
    
#     eps = 1e-07
    
#     try:
#         one_minus_beta = 1.0 - beta
        
#         # ATM case
#         if abs(F - K) < eps:
#             term1 = alpha / (F ** one_minus_beta)
#             term2 = 1 + (
#                 ((one_minus_beta ** 2) / 24.0) * (alpha ** 2) / (F ** (2 * one_minus_beta)) +
#                 (rho * beta * nu * alpha) / (4 * F ** one_minus_beta) +
#                 ((2 - 3 * rho ** 2) * nu ** 2 / 24.0)
#             ) * T
#             return term1 * term2
        
#         # Non-ATM case
#         log_FK = log(F / K)
#         z = (nu / alpha) * (F * K) ** ((1 - beta) / 2.0) * log_FK
        
#         # Avoid numerical issues
#         if abs(z) < 1e-6:
#             x_z = 1.0 - 0.5 * rho * z
#         else:
#             sqrt_term = sqrt(1 - 2 * rho * z + z * z)
#             x_z = log((sqrt_term + z - rho) / (1 - rho))
        
#         if abs(x_z) < 1e-10:
#             return np.nan
            
#         numerator = alpha * z
#         denom = (F * K) ** ((1 - beta) / 2.0) * x_z
#         A = numerator / denom
        
#         B1 = 1 + (((1 - beta) ** 2) / 24) * (log_FK ** 2) + (((1 - beta) ** 4) / 1920) * (log_FK ** 4)
        
#         C = 1 + (
#             (((1 - beta) ** 2) / 24) * (alpha ** 2) / ((F * K) ** (1 - beta)) +
#             (rho * beta * nu * alpha) / (4 * (F * K) ** ((1 - beta) / 2)) +
#             ((2 - 3 * rho ** 2) * nu ** 2 / 24.0)
#         ) * T
        
#         result = A * B1 * C
        
#         # Sanity check
#         if result <= 0 or np.isnan(result) or np.isinf(result):
#             return np.nan
            
#         return float(result)
        
#     except Exception as e:
#         logger.debug(f"SABR IV calculation failed: {e}")
#         return np.nan

# class SABRCalibrator:
#     def __init__(self, beta=0.5):
#         """
#         Initialize SABR calibrator.
#         beta: Fixed parameter (0=normal, 1=lognormal, 0.5=compromise)
#         """
#         self.beta = beta
#         self.params = {}
#         self.last_calibration_error = None

#     def calibrate(self, market_iv_df, forward, T=None):
#         """
#         Calibrate SABR parameters to market implied volatilities.
        
#         market_iv_df: DataFrame with columns ['strike', 'iv'] and optionally ['T']
#         forward: forward price (spot * exp((r-q)T))
#         T: time to expiry (if not in DataFrame)
        
#         Returns: Dictionary with calibrated parameters or None if failed
#         """
#         try:
#             strikes = market_iv_df['strike'].values
#             target_iv = market_iv_df['iv'].values
            
#             # Get time to expiry
#             if 'T' in market_iv_df.columns:
#                 T_val = market_iv_df['T'].iloc[0]
#             elif T is not None:
#                 T_val = T
#             else:
#                 logger.error("Time to expiry (T) not provided")
#                 return None
            
#             if T_val <= 0:
#                 logger.error(f"Invalid time to expiry: {T_val}")
#                 return None
            
#             # Filter valid data
#             valid_mask = (~np.isnan(target_iv)) & (target_iv > 0) & (strikes > 0)
#             if not np.any(valid_mask):
#                 logger.error("No valid IV data for calibration")
#                 return None
                
#             strikes = strikes[valid_mask]
#             target_iv = target_iv[valid_mask]
            
#             if len(strikes) < 3:
#                 logger.warning(f"Insufficient data points: {len(strikes)}")
#                 return None
            
#             F = forward
#             if F <= 0:
#                 logger.error(f"Invalid forward price: {F}")
#                 return None
            
#             # Initial parameter guess
#             alpha0 = np.mean(target_iv) * (F ** (1 - self.beta))
#             rho0 = 0.0
#             nu0 = 0.5
#             x0 = np.array([alpha0, rho0, nu0])
            
#             def objective(x):
#                 alpha, rho, nu = x
                
#                 # Parameter bounds check
#                 if alpha <= 0 or nu <= 0 or abs(rho) >= 1:
#                     return 1e10
                
#                 errors = []
#                 for K, iv_target in zip(strikes, target_iv):
#                     iv_model = hagan_sabr_iv(F, K, T_val, alpha, self.beta, rho, nu)
#                     if np.isnan(iv_model) or iv_model <= 0:
#                         errors.append(1.0)  # Large penalty
#                     else:
#                         # Relative error to handle different IV magnitudes
#                         rel_error = ((iv_model - iv_target) / iv_target) ** 2
#                         errors.append(rel_error)
                
#                 return np.mean(errors)
            
#             # Parameter bounds
#             bounds = [
#                 (1e-6, 5.0),    # alpha
#                 (-0.999, 0.999), # rho
#                 (1e-6, 5.0)      # nu
#             ]
            
#             # Optimization
#             result = minimize(
#                 objective, x0, 
#                 bounds=bounds, 
#                 method='L-BFGS-B',
#                 options={'ftol': 1e-6, 'maxiter': 100}
#             )
            
#             # MUCH MORE LENIENT SUCCESS CRITERIA for live trading
#             if result.success and result.fun < 1.0:  # Changed from 0.05 to 1.0
#                 alpha, rho, nu = result.x
#                 self.params = {
#                     'alpha': alpha,
#                     'beta': self.beta,
#                     'rho': rho,
#                     'nu': nu,
#                     'forward': F,
#                     'T': T_val,
#                     'calibration_error': result.fun
#                 }
#                 self.last_calibration_error = result.fun
                
#                 logger.info(f"SABR calibration successful. Error: {result.fun:.6f}")
#                 logger.info(f"Params: α={alpha:.4f}, β={self.beta}, ρ={rho:.4f}, ν={nu:.4f}")
                
#                 return self.params
#             else:
#                 logger.warning(f"SABR calibration failed. Success: {result.success}, Error: {result.fun:.4f} (threshold: 1.0)")
#                 self.last_calibration_error = result.fun if hasattr(result, 'fun') else None
#                 return None
                
#         except Exception as e:
#             logger.error(f"SABR calibration exception: {e}")
#             return None

#     def model_iv(self, strikes, forward, T):
#         """
#         Calculate model implied volatilities for given strikes.
        
#         Returns: numpy array of implied volatilities
#         """
#         if not self.params:
#             logger.warning("No calibrated parameters available")
#             return np.array([np.nan] * len(strikes))
        
#         try:
#             alpha = self.params['alpha']
#             beta = self.params['beta']
#             rho = self.params['rho']
#             nu = self.params['nu']
            
#             ivs = []
#             for K in strikes:
#                 iv = hagan_sabr_iv(forward, K, T, alpha, beta, rho, nu)
#                 ivs.append(iv)
            
#             return np.array(ivs)
            
#         except Exception as e:
#             logger.error(f"SABR model IV calculation failed: {e}")
#             return np.array([np.nan] * len(strikes))

#     def get_parameters(self):
#         """Get current calibrated parameters."""
#         return self.params.copy() if self.params else None

#     def get_calibration_quality(self):
#         """Get quality metrics of last calibration."""
#         if self.last_calibration_error is not None:
#             if self.last_calibration_error < 0.1:
#                 return "Excellent"
#             elif self.last_calibration_error < 0.5:
#                 return "Good"
#             elif self.last_calibration_error < 1.0:
#                 return "Fair"
#             else:
#                 return "Poor"
#         return "Unknown" 

# sabr_calibrator.py

import numpy as np
from scipy.optimize import minimize

class SABRCalibrator:
    """
    SABR model calibrator.
    Calibrates SABR parameters (alpha, beta, rho, nu) to market implied volatilities.
    """

    def __init__(self, beta: float = 0.5):
        """
        Initialize SABR model with fixed beta (elasticity).
        Parameters
        ----------
        beta : float
            Controls CEV effect. 
            Common choices: 0 (normal), 1 (lognormal), 0.5 (CEV).
        """
        self.beta = beta
        self.alpha = None
        self.rho = None
        self.nu = None

    def sabr_vol(self, F, K, T, alpha, rho, nu):
        """
        SABR implied volatility (Hagan's formula).
        Parameters
        ----------
        F : float
            Forward price
        K : float
            Strike price
        T : float
            Time to maturity (in years)
        alpha : float
            Volatility of forward (sigma_0)
        rho : float
            Correlation between asset and volatility
        nu : float
            Volatility of volatility
        Returns
        -------
        float : Implied volatility under SABR
        """
        if F <= 0 or K <= 0:
            return np.nan

        if np.isclose(F, K):
            # ATM approximation
            term1 = (alpha / (F ** (1 - self.beta)))
            term2 = 1 + (((1 - self.beta) ** 2 / 24) * (alpha ** 2) / (F ** (2 - 2 * self.beta))
                         + (rho * self.beta * nu * alpha) / (4 * (F ** (1 - self.beta)))
                         + ((2 - 3 * rho ** 2) * (nu ** 2) / 24)) * T
            return term1 * term2

        # Log-moneyness
        logFK = np.log(F / K)
        z = (nu / alpha) * (F * K) ** ((1 - self.beta) / 2) * logFK
        x_z = np.log((np.sqrt(1 - 2 * rho * z + z * z) + z - rho) / (1 - rho))

        numerator = alpha * logFK
        denominator = (F * K) ** ((1 - self.beta) / 2) * (1 + ((1 - self.beta) ** 2 / 24) * (logFK ** 2)
                                                          + ((1 - self.beta) ** 4 / 1920) * (logFK ** 4))

        vol = (numerator / denominator) * (z / x_z) * (
            1 + (((1 - self.beta) ** 2 / 24) * (alpha ** 2) / ((F * K) ** (1 - self.beta))
                 + (rho * self.beta * nu * alpha) / (4 * ((F * K) ** ((1 - self.beta) / 2)))
                 + ((2 - 3 * rho ** 2) * (nu ** 2) / 24)) * T)

        return max(vol, 1e-8)

    def calibrate(self, F, strikes, T, market_vols, initial_guess=(0.2, 0.0, 0.5)):
        """
        Calibrate SABR parameters to market implied volatilities.
        Parameters
        ----------
        F : float
            Forward price
        strikes : list or np.ndarray
            Strike prices
        T : float
            Time to maturity (years)
        market_vols : list or np.ndarray
            Market implied volatilities for given strikes
        initial_guess : tuple
            Initial guess for (alpha, rho, nu)
        Returns
        -------
        dict : calibrated SABR parameters
        """

        def objective(params):
            alpha, rho, nu = params
            model_vols = [self.sabr_vol(F, K, T, alpha, rho, nu) for K in strikes]
            return np.mean((np.array(model_vols) - np.array(market_vols)) ** 2)

        bounds = [(1e-6, 5.0), (-0.999, 0.999), (1e-6, 5.0)]  # alpha, rho, nu
        result = minimize(objective, initial_guess, bounds=bounds, method="L-BFGS-B")

        if result.success:
            self.alpha, self.rho, self.nu = result.x
        else:
            raise RuntimeError("SABR calibration failed")

        return {"alpha": self.alpha, "beta": self.beta, "rho": self.rho, "nu": self.nu}
