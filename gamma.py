import math
def gamma(spot,strike,years,iv,rate=0.0,dividend=0.0):
    if not all(math.isfinite(x) for x in (spot,strike,years,iv,rate,dividend)) or min(spot,strike,years,iv)<=0:
        raise ValueError("Positive spot, strike, time and decimal IV required")
    d1=(math.log(spot/strike)+(rate-dividend+iv*iv/2)*years)/(iv*math.sqrt(years))
    return math.exp(-dividend*years-d1*d1/2)/(math.sqrt(2*math.pi)*spot*iv*math.sqrt(years))
def exposure(spot,strike,years,iv,oi,multiplier=1000,sign=1):
    if oi<0 or sign not in (-1,0,1):raise ValueError("Invalid OI or assumed sign")
    return sign*gamma(spot,strike,years,iv)*oi*multiplier*spot**2*0.01
if __name__=="__main__":
    assert gamma(60000,60000,1/365,.25)>gamma(60000,60000,30/365,.25)
    assert exposure(60000,60000,1/365,.25,100,sign=-1)<0
    print("Gamma kernel smoke tests passed")
