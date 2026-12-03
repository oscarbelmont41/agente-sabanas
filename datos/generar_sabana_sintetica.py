import numpy as np, pandas as pd
rng=np.random.default_rng(42)
OBJ="5500001234"                      # número objetivo FICTICIO
contactos=[f"55000{n:05d}" for n in rng.choice(99999,40,replace=False)]
peso=np.array([30,18,12]+[1]*37,float); peso/=peso.sum()  # 3 contactos frecuentes
def dms(v,h):
    d=int(abs(v)); m=int((abs(v)-d)*60); s=(abs(v)-d-m/60)*3600
    return f"{d}°{m:02d}'{s:05.2f}{h}\""
ant=[(19.30+rng.random()*0.25,-99.25+rng.random()*0.30,int(rng.choice([0,120,240])+rng.integers(0,60))) for _ in range(25)]
casa,trabajo=ant[0],ant[1]
rows=[];imeis=["350000000000011","350000000000029"]
fechas=pd.date_range("2025-01-03","2025-06-30")
for f in fechas:
    for _ in range(rng.poisson(16)):
        h=int(rng.choice(24,p=np.r_[[.5]*6,[3]*12,[2]*6]/np.r_[[.5]*6,[3]*12,[2]*6].sum()))
        t=f"{h:02d}:{rng.integers(60):02d}:{rng.integers(60):02d}"
        r=rng.random()
        if r<.78: tipo,b,dur="DATOS","internet.itelcel.com",int(rng.gamma(2,1500))
        elif r<.86: tipo,b,dur="MENSAJE ENTRANTE",rng.choice(contactos,p=peso),1
        elif r<.92: tipo,b,dur="VOZ ENTRANTE",rng.choice(contactos,p=peso),int(rng.gamma(1.5,40))
        elif r<.97: tipo,b,dur="VOZ SALIENTE",rng.choice(contactos,p=peso),int(rng.gamma(1.5,60))
        elif r<.99: tipo,b,dur="VOZ TRANSITO",rng.choice(contactos),int(rng.gamma(1.5,30))
        else: tipo,b,dur="MENSAJE SALIENTE",rng.choice(contactos,p=peso),1
        a=casa if (h<8 or h>20) else (trabajo if rng.random()<.6 else ant[rng.integers(2,25)])
        a_,b_=(OBJ,b) if tipo in("DATOS","VOZ SALIENTE","MENSAJE SALIENTE") else (b,OBJ)
        imei=imeis[1] if f>=pd.Timestamp("2025-05-15") else imeis[0]   # cambio de equipo
        lat,lon,az=(dms(a[0],"N"),dms(a[1],"W"),a[2]) if rng.random()>.1 else (None,None,None)
        rows.append([OBJ,tipo,a_,b_,f,t,dur,imei,lat,lon,az])
cols=["Telefono","Tipo","Numero A","Numero B","Fecha","Hora","Durac. Seg.","IMEI","LATITUD","LONGITUD","Azimuth"]
df=pd.DataFrame(rows,columns=cols)
df.to_excel("sabana_sintetica_5500001234.xlsx",index=False,sheet_name="5500001234-parte_001_de_001")
print(df.shape); print(df.Tipo.value_counts())
