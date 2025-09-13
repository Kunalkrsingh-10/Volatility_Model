# models/sabr_calibrator.py
import numpy as np
from scipy.optimize import minimize
from math import log, sqrt

def hagan_sabr_iv(F, K, T, alpha, beta, rho, nu):
    """
    Hagan 2002 SABR implied volatility approximation for normal F? We'll use lognormal form.
    F: forward (approx spot*exp((r-q)T)) - for short T we can use spot
    """
    if K <= 0 or F <= 0:
        return np.nan
    eps = 1e-07
    if abs(F-K) < eps:
        # ATM formula
        FK = F*K
        z = nu/alpha * (FK)**((1-beta)/2) * log(F/K + eps)
    # Use Hagan lognormal SABR formula implementation (commonly used)
    try:
        one_minus_beta = 1.0 - beta
        # Avoid dividing by zero
        if abs(F-K) < 1e-12:
            # ATM vol (approx)
            term1 = (alpha / (F**(one_minus_beta)))
            term2 = 1 + ( ( ( (1 - beta)**2 )/24.0 ) * (alpha**2)/(F**(2*one_minus_beta)) + (rho*beta*nu*alpha)/(4*F**(one_minus_beta)) + ( (2 - 3*rho**2)*nu**2 / 24.0 ) ) * T
            return term1*term2
        z = (nu/alpha) * (F*K)**((1-beta)/2.0) * log(F/K)
        x_z = np.log( (np.sqrt(1 - 2*rho*z + z*z) + z - rho) / (1 - rho) )
        numerator = alpha * z
        denom = (F*K)**((1-beta)/2.0) * x_z
        A = numerator/denom
        B1 = 1 + ( ((1 - beta)**2)/24 ) * (np.log(F/K)**2) + (( (1-beta)**4 )/1920) * (np.log(F/K)**4)
        C = 1 + ( (( (1 - beta)**2 )/24 ) * (alpha**2)/( (F*K)**(1-beta) ) + (rho*beta*nu*alpha)/(4*(F*K)**((1-beta)/2)) + ( (2 - 3*rho**2)*nu**2 / 24.0 ) ) * T
        return float(A*B1*C)
    except Exception:
        return np.nan

class SABRCalibrator:
    def __init__(self, beta=0.5):
        # beta fixed often (0 = normal, 1=lognormal), set 0.5 as typical compromise
        self.beta = beta
        self.params = {}

    def calibrate(self, market_iv_df, forward):
        """
        market_iv_df: DataFrame with columns ['strike', 'iv'] (iv in absolute vol)
        forward: forward price (spot * exp((r-q)T))
        Returns (alpha, beta, rho, nu)
        """
        strikes = market_iv_df['strike'].values
        target_iv = market_iv_df['iv'].values
        T = market_iv_df['T'].iloc[0] if 'T' in market_iv_df.columns else 0.01
        F = forward

        # initial guess
        alpha0 = 0.2
        rho0 = 0.0
        nu0 = 0.5
        x0 = np.array([alpha0, rho0, nu0])

        def objective(x):
            alpha, rho, nu = x
            beta = self.beta
            errs = []
            for K, ivm in zip(strikes, target_iv):
                iv_model = hagan_sabr_iv(F, K, T, alpha, beta, rho, nu)
                if np.isnan(iv_model):
                    errs.append(1.0)
                else:
                    errs.append((iv_model - ivm)**2)
            return np.mean(errs)

        bounds = [(1e-4, 5.0), (-0.999, 0.999), (1e-4, 5.0)]
        res = minimize(objective, x0, bounds=bounds, method='L-BFGS-B')
        if res.success:
            alpha, rho, nu = res.x
            self.params = {'alpha':alpha, 'beta':self.beta, 'rho':rho, 'nu':nu}
            return self.params
        else:
            self.params = {'alpha':alpha0, 'beta':self.beta, 'rho':rho0, 'nu':nu0}
            return self.params

    def model_iv(self, strikes, forward, T):
        """Return implied vols for strikes (array) using fitted params"""
        if not self.params:
            return np.array([np.nan]*len(strikes))
        alpha = self.params['alpha']
        beta = self.params['beta']
        rho = self.params['rho']
        nu = self.params['nu']
        ivs = []
        for K in strikes:
            ivs.append(hagan_sabr_iv(forward, K, T, alpha, beta, rho, nu))
        return np.array(ivs)
