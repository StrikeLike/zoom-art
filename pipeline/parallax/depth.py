import cv2, numpy as np
s=cv2.imread('half.jpg'); H,W=s.shape[:2]
polys={
 'lover':([(195,2080),(240,2050),(300,2075),(320,2150),(350,2190),(590,2010),(640,2030),(620,2100),(430,2250),(480,2280),(680,2320),(680,2400),(540,2420),(300,2440),(170,2450),(140,2400),(185,2280),(190,2160)],0.85),
 'old':([(1795,1920),(1840,1880),(1880,1910),(1890,1990),(1900,2050),(1870,2150),(1860,2300),(1780,2330),(1700,2300),(1690,2120),(1590,2060),(1540,2030),(1540,1990),(1620,1970),(1730,1960),(1790,1990)],0.7),
 'putti':([(1250,2010),(1290,1960),(1340,1950),(1390,1990),(1400,2100),(1420,2160),(1250,2170),(1180,2160),(1175,2060),(1210,2010)],0.75),
 'cupid':([(0,1240),(60,1220),(110,1280),(110,1240),(160,1230),(200,1270),(220,1350),(200,1420),(240,1500),(250,1600),(240,1700),(150,1720),(40,1700),(0,1700)],0.55),
}
yy=np.linspace(0,1,H,dtype=np.float32)[:,None]
D=(np.clip((yy-0.2)/0.8,0,1)**1.4*0.6)*np.ones((1,W),np.float32)
# right-hand tree trunk and left pedestal a bit nearer
woman=cv2.imread('mask_woman.png',0)>0
layers=[(woman.astype(np.uint8),1.0)]
for n,(pts,d) in polys.items():
    m=np.zeros((H,W),np.uint8); cv2.fillPoly(m,[np.array(pts,np.int32)],1); layers.append((m,d))
for m,d in layers:
    m=cv2.dilate(m,np.ones((9,9),np.uint8))
    D=np.where(m>0,np.maximum(D,d),D)
D=cv2.GaussianBlur(D,(0,0),9)
np.save('depth_half.npy',D)
cv2.imwrite('depth_vis.jpg',cv2.resize((D*255).astype(np.uint8),(W//2,H//2)))
