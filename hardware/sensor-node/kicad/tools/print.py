import sys, pymupdf
s=pymupdf.open(sys.argv[1]); d=pymupdf.open("pdf",s.convert_to_pdf()); r=d[0].rect; mm=72/25.4
print("svg size mm", r.width/mm, r.height/mm)
o=pymupdf.open(); p=o.new_page(width=612,height=792); x=(612-r.width)/2; y=60
p.show_pdf_page(pymupdf.Rect(x,y,x+r.width,y+r.height),d,0)
p.insert_text((40,30),"Carrier v1 fit check, top view. Print at 100 % (no fit-to-page). Check the bar is exactly 100 mm first.",fontsize=10)
Y=y+r.height+35; p.draw_line((x,Y),(x+100*mm,Y),width=1)
for i in range(0,101,10): p.draw_line((x+i*mm,Y-5),(x+i*mm,Y+5),width=.5); p.insert_text((x+i*mm-4,Y+16),str(i),fontsize=8)
p.insert_text((40,Y+45),"Push each real module's pins through the paper: U1 ESP32, U2 RS485, U3/U4 ADS1115,",fontsize=10)
p.insert_text((40,Y+58),"U5 level shifter, U6 buck, U7 HX711, U8 radar, F1 fuse.",fontsize=10)
p.insert_text((40,Y+75),"Parts side up, except U8 (antenna side up) and U3/U4 (upright, parts toward the printed pin names).",fontsize=10)
p.insert_text((40,Y+88),"Each module's pin labels must match the printed ones. Check U2 first.",fontsize=10)
o.save(sys.argv[2]); p.get_pixmap(dpi=90).save(sys.argv[3])
