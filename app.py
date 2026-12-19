"""Pixel Art Generator. Графический интерфейс на Tkinter."""
import os
import psycopg
import subprocess
from server import connection_info
import sys
import tkinter as tk
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw
from pixels import Settings, read_image, convert, enlarge, stylesheet
from storage import Library, ROOT

PURPLE, INK, SOFT, LINE, PAPER = "#6946ed", "#212039", "#69677d", "#e4e3ec", "#f4f4fa"
WHITE = "#ffffff"
SAMPLE = ROOT/"lighthouse.png"


def ghost():
    """Пиксельный знак редактора."""
    img = Image.new("RGBA",(12,12))
    d = ImageDraw.Draw(img)
    for i, row in enumerate(["000111111000","001111111100","011111111110","111111111111",
                             "112221122211","112331123311","112331123311","111111111111",
                             "111111111111","111111111111","111001100111","110001100011"]):
        for j,k in enumerate(row):
            if k!="0":
                d.point((j,i),fill={"1":PURPLE,"2":WHITE,"3":INK}[k])
    return img


class Studio:
    def __init__(self, root, database):
        self.root = root
        root.title("Pixel Art Generator")
        root.geometry(f"{min(1260,root.winfo_screenwidth()-24)}x{min(790,root.winfo_screenheight()-96)}")
        root.minsize(890,560)
        self.icon = ImageTk.PhotoImage(ghost().resize((48,48),Image.Resampling.NEAREST))
        root.iconphoto(True,self.icon)
        self.lib = Library(database)
        self.c = tk.Canvas(root,highlightthickness=0,bg=PAPER)
        self.c.pack(fill="both",expand=True)
        self.field = tk.Entry(root,relief="flat",font=("Segoe UI",13),bg=PAPER,fg=INK)
        self.c.bind("<Configure>",lambda e:self.draw())
        self.c.bind("<Motion>", self.hover)
        self.c.bind("<Button-1>", self.press)
        self.c.bind("<B1-Motion>", self.drag)
        self.c.bind("<ButtonRelease-1>", self.release)
        root.bind("<Escape>",lambda e:self.close())
        root.bind("<Return>",lambda e:self.confirm() if self.modal else None)
        root.bind("<Control-o>",lambda e:self.open_file() if not self.modal else None)
        root.bind("<Control-s>",lambda e:self.dialog("save") if not self.modal and not self.gallery else None)
        root.bind("<Control-e>",lambda e:self.dialog("export") if not self.modal and not self.gallery else None)
        self.gallery = False
        self.page = 0
        self.modal = self.dragger = self.timer = None
        self.message = ""
        self.kind, self.scale = "PNG", 8
        self.s = 1
        self.buttons = []
        self.rows = []
        self.load(SAMPLE.read_bytes(),"Маяк.png")

    def load(self, content, name, opt=Settings(), title=None, key=None):
        image = read_image(BytesIO(content))
        self.source, self.name, self.title = content,name,title or Path(name).stem
        self.image = image
        self.opt,self.key = opt,key
        self.gridlines,self.mode,self.split = False,"Пиксели",.5
        self.gallery = False
        self.message = ""
        self.render()

    def render(self):
        palette = self.lib.palettes[self.opt.palette_code][1]
        self.art,self.colors = convert(self.image,self.opt,palette)
        self.draw()

    def change(self,**params):
        before = self.opt
        self.opt = replace(before,**params)
        try:
            self.render()
        except ValueError as exc:
            self.opt = before
            self.toast(str(exc))
        else:
            if before!=self.opt:
                self.key = None

    def reset(self):
        self.mode,self.gridlines,self.split = "Пиксели",False,.5
        self.change(**vars(Settings()))

    def view(self,mode):
        self.mode = mode
        self.draw()

    def toggle(self):
        self.gridlines = not self.gridlines
        self.draw()

    def open_file(self):
        file = filedialog.askopenfilename(parent=self.root,title="Открыть изображение",
            filetypes=[("Изображения","*.png *.jpg *.jpeg *.webp"),("Все файлы","*.*")])
        if file:
            self.open_path(Path(file))

    def open_path(self, path):
        try:
            if path.stat().st_size>32*1024**2:
                raise ValueError("Размер файла превышает 32 МБ.")
            self.load(path.read_bytes(),path.name)
        except (ValueError,OSError,Image.DecompressionBombError,SyntaxError) as err:
            self.toast(str(err) if isinstance(err,ValueError) else "Не удалось открыть файл. Выберите PNG, JPEG или WebP.")

    def show(self,yes=True,page=0):
        self.gallery,self.page = yes,page
        if yes:
            self.rows = self.lib.projects()
        self.draw()

    def restore(self,key):
        self.load(*self.lib.load(key),key=key)

    def dialog(self,mode,key=None):
        self.modal,self.target = mode,key
        if mode=="save":
            self.field.delete(0,"end")
            self.field.insert(0,self.title[:60])
            self.field.selection_range(0,"end")
        self.draw()
        if mode=="save":
            self.field.focus_set()

    def close(self):
        if not self.modal and self.gallery:
            self.gallery=False
        self.modal=None
        self.c.focus_set()
        self.draw()

    def confirm(self):
        try:
            if self.modal=="save":
                title = self.field.get().strip()
                if not 1<=len(title)<=60:
                    return self.toast("Введите название от 1 до 60 символов.")
                self.key = self.lib.save(title,self.source,self.name,self.opt,self.art,self.colors)
                self.title = title
                self.close()
                self.toast("Работа сохранена в галерее")
            elif self.modal=="delete":
                self.lib.remove(self.target)
                if self.target==self.key:
                    self.key=None
                self.modal=None
                self.show(True,max(0,min(self.page,(len(self.rows)-2)//6)))
            elif self.modal=="export":
                ext = "."+self.kind.lower()
                base = "".join(c for c in self.title if c.isalnum() or c in " _-")[:45]
                dest = filedialog.asksaveasfilename(parent=self.root,title="Экспорт",
                    initialfile=(base or "Pixel")+"-"+str(self.opt.grid)+ext,
                    defaultextension=ext,filetypes=[(self.kind,"*"+ext)])
                if dest:
                    self.export(Path(dest))
        except (ValueError,psycopg.Error,OSError):
            self.toast("Операция не выполнена. Проверьте путь и права на запись.")

    def export(self,path):
        if self.kind=="PNG":
            enlarge(self.art,self.scale).save(path,"PNG")
        else:
            path.write_text(stylesheet(self.art,self.scale),encoding="utf-8")
        if self.key:
            self.lib.log(self.key,self.kind,self.scale)
        self.close()
        self.toast("Файл сохранён  ·  "+path.name[:42])

    def toast(self,message):
        if self.timer:
            self.root.after_cancel(self.timer)
        self.message = message
        self.draw()
        self.timer = self.root.after(2750,self.clear)

    def clear(self):
        self.message = ""
        self.timer=None
        self.draw()

    # Все координаты интерфейса заданы для рабочего поля 1260 на 790.
    def xy(self,x,y):
        return round(x*self.s+self.dx),round(y*self.s+self.dy)

    def box(self,x,y,w,h,fill,r=0,border=""):
        x1,y1=self.xy(x,y)
        x2,y2=self.xy(x+w,y+h)
        if not r:
            return self.c.create_rectangle(x1,y1,x2,y2,fill=fill,outline=border)
        r=min(r,w/2,h/2)*self.s
        points=[x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,
                x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1]
        self.c.create_polygon(points,fill=fill,outline=border,smooth=True,splinesteps=18)

    def line(self,x,y,u,v,col=LINE,width=1):
        self.c.create_line(*self.xy(x,y),*self.xy(u,v),fill=col,width=max(1,round(width*self.s)))

    def dot(self,x,y,r,col,border=""):
        self.c.create_oval(*self.xy(x-r,y-r),*self.xy(x+r,y+r),fill=col,outline=border)

    def text(self,x,y,label,size=15,color=INK,bold=False,anchor="w"):
        self.c.create_text(*self.xy(x,y),text=label,font=("Segoe UI",-round(size*self.s),
                           "bold" if bold else "normal"),fill=color,anchor=anchor)

    def picture(self,img,x,y,w,h,hard=False):
        target=(max(1,round(w*self.s)),max(1,round(h*self.s)))
        photo=ImageTk.PhotoImage(img.resize(target,Image.Resampling.NEAREST if hard else Image.Resampling.LANCZOS))
        self.photos.append(photo)
        self.c.create_image(*self.xy(x,y),image=photo,anchor="nw")

    def zone(self,x,y,w,h,fn,slide=False):
        self.buttons.append((x,y,x+w,y+h,fn,slide))

    def hit(self,e):
        x,y=(e.x-self.dx)/self.s,(e.y-self.dy)/self.s
        return next((z for z in reversed(self.buttons) if z[0]<=x<=z[2] and z[1]<=y<=z[3]),None)

    def hover(self,e):
        z=self.hit(e)
        self.c.config(cursor=("sb_h_double_arrow" if z[5] else "hand2") if z else "")

    def press(self,e):
        z=self.hit(e)
        self.dragger=None
        if z:
            if z[5]:
                self.dragger=z
                self.drag(e)
            else:
                z[4]()

    def drag(self,e):
        if self.dragger:
            x,_,x2,_,fn,_=self.dragger
            fn(min(1,max(0,((e.x-self.dx)/self.s-x)/(x2-x))))

    def release(self,e):
        self.dragger=None

    def button(self,x,y,w,h,label,fn,bg=WHITE,fg=INK,edge=LINE,sz=15):
        self.box(x,y,w,h,bg,10,edge)
        self.text(x+w/2,y+h/2,label,sz,fg,True,"center")
        self.zone(x,y,w,h,fn)

    def switch(self,x,y,w,h,options,value,fn):
        self.box(x,y,w,h,"#f0eff6",10)
        unit=(w-8)/len(options)
        for i,k in enumerate(options):
            a=x+4+i*unit
            if k==value:
                self.box(a,y+4,unit,h-8,WHITE,7,"#dedce9")
            self.text(a+unit/2,y+h/2,k,14,PURPLE if k==value else SOFT,True,"center")
            self.zone(a,y,unit,h,lambda t=k:fn(t))

    def slider(self,y,label,field,lo,hi,caption):
        x,w=886,318
        v=getattr(self.opt,field)
        self.text(x,y,label,16,INK,True)
        self.text(x+w,y,caption,15,PURPLE,True,"e")
        end=w*(v-lo)/(hi-lo)
        self.box(x,y+25,w,6,"#e8e7f1",3)
        if end>0:
            self.box(x,y+25,end,6,PURPLE,3)
        self.dot(x+end,y+28,9,PURPLE)
        self.dot(x+end,y+28,4,WHITE)
        self.zone(x,y+14,w,27,lambda t:self.change(**{field:round(lo+(hi-lo)*t)}),True)

    def draw(self):
        w,h=self.c.winfo_width(),self.c.winfo_height()
        if w<100 or h<100:
            return
        self.s=min(w/1260,h/790)
        self.dx,self.dy=(w-1260*self.s)/2,(h-790*self.s)/2
        self.c.delete("all")
        self.field.place_forget()
        self.buttons,self.photos=[],[]
        self.box(-self.dx/self.s,0,w/self.s,81,WHITE)
        self.line(0,81,1260,81)
        self.picture(ghost(),32,22,36,36,True)
        self.text(80,39,"Pixel Art",28,INK,True)
        for t,x,selected in [("Редактор",544,not self.gallery),("Мои работы",700,self.gallery)]:
            self.text(x,40,t,17,PURPLE if selected else SOFT,True,"center")
            if selected:
                self.box(x-62,77,124,4,PURPLE,2)
            self.zone(x-70,11,140,68,lambda v=t:self.show(v=="Мои работы"))
        self.button(1020,17,208,46,"＋  Открыть фото",self.open_file,INK,WHITE,"",16)
        if self.gallery:
            self.draw_gallery()
        else:
            self.editor()
        if self.modal:
            self.draw_dialog()
        if self.message:
            tw=min(842,len(self.message)*9+64)
            self.box(630-tw/2,702,tw,48,INK,12)
            self.text(630,726,self.message,15,WHITE,True,"center")

    def editor(self):
        self.box(30,108,802,652,WHITE,18,LINE)
        self.box(858,108,372,652,WHITE,18,LINE)
        self.switch(52,127,374,42,["Пиксели","Оригинал","Сравнить"],self.mode,self.view)
        self.button(699,128,111,40,"▦  Сетка",self.toggle,
                    "#eeebff" if self.gridlines else WHITE,PURPLE if self.gridlines else SOFT)
        x,y,w,h=52,187,758,505
        self.box(x,y,w,h,"#eeeef6",6)
        ratio=(self.image if self.mode=="Оригинал" else self.art)
        fit=min(w/ratio.width,h/ratio.height)
        pw,ph=round(ratio.width*fit),round(ratio.height*fit)
        x+=round((w-pw)/2)
        y+=round((h-ph)/2)
        size=(max(1,round(pw*self.s)),max(1,round(ph*self.s)))
        view=self.art.resize(size,Image.Resampling.NEAREST)
        if self.mode!="Пиксели":
            orig=self.image.resize(size,Image.Resampling.BILINEAR)
            if self.mode=="Оригинал":
                view=orig
            else:
                view.paste(orig.crop((0,0,round(self.split*size[0]),size[1])),(0,0))
        if view.getextrema()[3][0]<255:
            tile=Image.new("RGBA",(24,24),"#f9f9ff")
            d=ImageDraw.Draw(tile)
            d.rectangle((0,0,11,11),fill="#ddddea")
            d.rectangle((12,12,23,23),fill="#ddddea")
            base=Image.new("RGBA",size)
            for i in range(0,size[0],24):
                for j in range(0,size[1],24):
                    base.paste(tile,(i,j))
            view=Image.alpha_composite(base,view)
        if self.gridlines and self.mode!="Оригинал":
            view=view.convert("RGB")
            d=ImageDraw.Draw(view,"RGBA")
            start=round(size[0]*self.split) if self.mode=="Сравнить" else 0
            for i in range(1,self.art.width):
                u=round(size[0]*i/self.art.width)
                if u>=start:
                    d.line((u,0,u,size[1]),fill=(25,18,55,70))
            for j in range(1,self.art.height):
                v=round(size[1]*j/self.art.height)
                d.line((start,v,size[0],v),fill=(25,18,55,70))
        self.picture(view,x,y,pw,ph,True)
        if self.mode=="Сравнить":
            m=x+pw*self.split
            self.line(m,y,m,y+ph,WHITE,3)
            self.dot(m,y+ph/2,19,WHITE)
            self.text(m,y+ph/2-2,"‹ ›",20,INK,True,"center")
            self.zone(x,y,pw,ph,self.divide,True)
        name=self.name if len(self.name)<29 else self.name[:22]+"…"+self.name[-4:]
        self.text(54,725,name,15,INK,True)
        self.text(431,725,f"{self.image.width} × {self.image.height}  →  {self.art.width} × {self.art.height} px",15,SOFT,False,"center")
        self.text(806,725,f"Цветов: {len(self.colors)}",15,SOFT,False,"e")
        self.text(884,147,"Настройки",22,INK,True)
        self.text(1204,148,"↺  Сбросить",14,PURPLE,True,"e")
        self.zone(1095,127,114,42,self.reset)
        self.line(884,183,1204,183)
        self.slider(212,"Размер сетки","grid",12,160,f"{self.art.width} × {self.art.height}")
        self.text(886,286,"Палитра",16,INK,True)
        opt=self.opt
        name,swatches=self.lib.palettes[opt.palette_code]
        self.text(1204,286,name,14,SOFT,False,"e")
        for i,(code,(label,sw)) in enumerate(self.lib.palettes.items()):
            u=886+i*65
            self.box(u,308,58,43,WHITE,8,PURPLE if code==opt.palette_code else LINE)
            cs=sw or ["#ee486d","#ffb441","#68c68c","#53b8e4","#8347e6"]
            for j,c in enumerate(cs):
                self.box(u+5+48*j/len(cs),314,48/len(cs)+.2,31,c)
            self.zone(u,306,58,48,lambda val=code:self.change(palette_code=val))
        self.text(886,385,"Число цветов" if not swatches else "Оттенки палитры",16,INK,True)
        if not swatches:
            self.switch(885,408,320,41,[4,8,16,32],opt.color_limit,lambda v:self.change(color_limit=v))
        else:
            for j,c in enumerate(swatches):
                self.box(886+j*318/len(swatches),410,318/len(swatches)+.1,34,c)
        self.slider(481,"Яркость","brightness",-50,50,str(opt.brightness))
        self.slider(550,"Контраст","contrast",-50,50,str(opt.contrast))
        self.text(886,625,"Дизеринг",16,INK,True)
        self.box(1159,612,46,26,PURPLE if opt.dithering else "#cbcbd9",13)
        self.dot(1192 if opt.dithering else 1172,625,10,WHITE)
        self.zone(883,603,324,43,lambda:self.change(dithering=not opt.dithering))
        self.line(884,664,1204,664)
        self.button(884,687,150,49,"Сохранить",lambda:self.dialog("save"))
        self.button(1046,687,159,49,"↓  Экспорт",lambda:self.dialog("export"),PURPLE,WHITE,"",16)

    def divide(self,t):
        self.split=t
        self.draw()

    def draw_gallery(self):
        self.text(34,135,"Мои работы",28,INK,True)
        self.text(1224,136,f"Всего: {len(self.rows)}",16,SOFT,False,"e")
        if not self.rows:
            self.text(630,352,"Здесь появятся сохранённые работы",24,INK,True,"center")
            self.button(514,401,232,49,"Перейти в редактор",lambda:self.show(False),PURPLE,WHITE,"")
        for i,r in enumerate(self.rows[self.page*6:self.page*6+6]):
            x,y=32+404*(i%3),181+267*(i//3)
            self.box(x,y,386,249,WHITE,16,LINE)
            self.box(x+12,y+12,362,161,PAPER,8)
            im=Image.open(BytesIO(r["preview"]))
            scale=min(362/im.width,161/im.height)
            self.picture(im,x+193-im.width*scale/2,y+92-im.height*scale/2,im.width*scale,im.height*scale,True)
            name=r["title"]
            self.text(x+16,y+195,name[:25]+("…" if len(name)>25 else ""),17,INK,True)
            self.text(x+16,y+222,f'{r["palette"]}   ·   {r["grid"]} px   ·   Цветов: {r["n"]}',13,SOFT)
            self.zone(x,y,386,249,lambda k=r["id"]:self.restore(k))
            self.button(x+339,y+183,33,33,"×",lambda k=r["id"]:self.dialog("delete",k),WHITE,SOFT)
        if self.page:
            self.button(34,718,135,45,"‹   Назад",lambda:self.show(True,self.page-1))
        if 6*(self.page+1)<len(self.rows):
            self.button(1091,718,135,45,"Далее   ›",lambda:self.show(True,self.page+1))

    def choose(self,field,value):
        setattr(self,field,value)
        self.draw()

    def draw_dialog(self):
        self.buttons=[]
        self.c.create_rectangle(0,0,self.c.winfo_width(),self.c.winfo_height(),fill="#19152b",stipple="gray50",outline="")
        exp=self.modal=="export"
        delete=self.modal=="delete"
        y,h=(180,426) if exp else (254,282)
        self.box(382,y,496,h,WHITE,19)
        self.text(414,y+42,"Экспорт" if exp else "Удалить работу?" if delete else "Сохранить работу",23,INK,True)
        self.button(811,y+23,37,37,"×",self.close,WHITE,SOFT,"",23)
        if exp:
            self.switch(414,y+83,432,47,["PNG","CSS"],self.kind,lambda v:self.choose("kind",v))
            self.text(414,y+157,"Растровое изображение с чёткими краями" if self.kind=="PNG"
                      else 'Стили для элемента <div class="pixel-art"></div>',15,SOFT)
            self.text(414,y+208,"Масштаб пикселя",16,INK,True)
            self.switch(414,y+232,432,46,[1,2,4,8,12,16],self.scale,lambda v:self.choose("scale",v))
            self.text(414,y+309,f"Итоговый размер  ·  {self.art.width*self.scale} × {self.art.height*self.scale} px",16,PURPLE,True)
        elif delete:
            self.text(414,y+110,"Выбранная версия будет удалена из галереи.",16)
            self.text(414,y+143,"Файлы на диске останутся на месте.",16,SOFT)
        else:
            self.text(414,y+91,"Название новой версии",16,SOFT)
            self.box(414,y+119,432,49,PAPER,9,LINE)
            self.field.place(x=self.xy(426,y+130)[0],y=self.xy(426,y+130)[1],width=405*self.s,height=28*self.s)
        self.button(414,y+h-77,432,48,"Сохранить "+self.kind if exp else "Удалить" if delete else "Сохранить",
                    self.confirm,"#bb304b" if delete else PURPLE,WHITE,"",16)


def main():
    root=tk.Tk()
    root.title("Pixel Art Generator")
    root.geometry("480x142")
    root.resizable(False,False)
    note=tk.Label(root,text="Запуск Pixel Art Generator\nПодключение к PostgreSQL…",
                  font=("Segoe UI",15),fg=INK,bg=PAPER)
    note.pack(fill="both",expand=True)
    root.update()
    try:
        with connection_info() as dsn:
            note.destroy()
            root.resizable(True,True)
            Studio(root,dsn)
            root.deiconify()
            root.mainloop()
    except (OSError,ValueError,psycopg.Error,RuntimeError,subprocess.SubprocessError) as err:
        messagebox.showerror("Pixel Art — PostgreSQL",str(err)[:900])
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


if __name__=="__main__":
    main()
