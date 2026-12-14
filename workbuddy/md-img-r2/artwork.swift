// Run swift artwork.swift --preview for a local proof, or omit the flag for dist.
import AppKit

let output = CommandLine.arguments.contains("--preview") ? ".local/artwork" : "dist"
let ink = 0x0C3032, mint = 0x85EFBE, paper = 0xF7F5E9, sea = 0x276358
let pale = 0xDEF5E6, warn = 0xFFDDA9, accent = 0xF59B6B
func rgb(_ h: Int) -> NSColor {
    NSColor(srgbRed: CGFloat(h >> 16)/255, green: CGFloat(h >> 8 & 255)/255,
            blue: CGFloat(h & 255)/255, alpha: 1)
}
func box(_ x: Int, _ y: Int, _ w: Int, _ h: Int, _ color: Int, _ r: Int = 0) {
    rgb(color).setFill()
    NSBezierPath(roundedRect: NSRect(x:x, y:y, width:w, height:h),
                 xRadius:CGFloat(r), yRadius:CGFloat(r)).fill()
}
func txt(_ s:String, _ x:Int, _ y:Int, _ sz:Int, _ col:Int = ink,
         _ bold:Bool = false, _ end:Int = 1530) {
    let face = NSFont.systemFont(ofSize:CGFloat(sz),weight:bold ? .bold : .regular)
    let attrs:[NSAttributedString.Key:Any] = [.font:face,.foregroundColor:rgb(col)]
    let width = (s as NSString).size(withAttributes:attrs).width
    precondition(width <= CGFloat(end - x),"Too wide: " + s)
    (s as NSString).draw(at:NSPoint(x:x,y:y),withAttributes:attrs)
}
func render(_ name:String, _ w:Int, _ h:Int, _ renderContent:()->Void) throws {
    let rep = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:w,pixelsHigh:h,
        bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,
        colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:rep)
    renderContent()
    NSGraphicsContext.restoreGraphicsState()
    try rep.representation(using:.png,properties:[:])!.write(to:
        URL(fileURLWithPath:output+"/"+name+".png"))
}
func picture(_ x:Int, _ y:Int, _ size:Int) {
    NSGraphicsContext.saveGraphicsState()
    let t = NSAffineTransform()
    t.translateX(by:CGFloat(x), yBy:CGFloat(y))
    t.scale(by: CGFloat(size)/512)
    t.concat()
    box(67,102,356,310,mint,58)
    box(97,132,296,250,ink,32)
    box(140,282,64,64,paper,32)
    let mountain = NSBezierPath()
    mountain.move(to:NSPoint(x:107,y:144))
    mountain.line(to:NSPoint(x:188,y:246))
    mountain.line(to:NSPoint(x:228,y:202))
    mountain.line(to:NSPoint(x:304,y:302))
    mountain.line(to:NSPoint(x:405,y:183))
    mountain.line(to:NSPoint(x:405,y:121))
    mountain.line(to:NSPoint(x:121,y:121))
    mountain.close()
    rgb(mint).setFill()
    mountain.fill()
    box(241,48,224,224,ink,112)
    box(258,65,190,190,paper,95)
    let check = NSBezierPath()
    check.lineWidth = 25
    check.lineCapStyle = .round
    check.lineJoinStyle = .round
    check.move(to:NSPoint(x:303,y:165))
    check.line(to:NSPoint(x:337,y:131))
    check.line(to:NSPoint(x:398,y:193))
    rgb(ink).setStroke()
    check.stroke()
    NSGraphicsContext.restoreGraphicsState()
}
try FileManager.default.createDirectory(atPath:output,withIntermediateDirectories:true)
try render("icon",512,512) { box(0,0,512,512,ink); picture(0,0,512) }

func card(_ i:Int, _ title:String, _ foot:String, _ inside:()->Void) throws {
    try render("demo-0"+String(i),1600,900) {
        box(0,0,1600,900,ink)
        picture(72,767,76)
        txt("行之 · Markdown 图片助手",162,783,36,paper,true,650)
        txt("免费版",656,788,26,mint,true)
        for k in 0..<3 {box(1328+k*65,803,55,9,k==i-1 ? mint : sea,4)}
        txt(title,83,600,78,paper,true)
        inside()
        txt(foot,88,54,29,mint,true)
        txt("虚构示例    /    0"+String(i),1290,54,27,paper)
    }
}
try card(1,"文章发出去，哪些图片可能看不到？","本地自检    /    无需配置图床") {
    box(86,151,664,392,0x184548,28)
    txt("游记.md    /    原稿节选",129,465,31,mint,true,725)
    for (k,row) in [("08","![封面](cover.jpg)"),("16","![山径](trail.png)"),("23","![日落]()")].enumerated() {
        txt(row.0,130,376-k*87,30,mint,true)
        txt(row.1,208,370-k*87,41,paper,false,725)
    }
    box(780,151,734,392,paper,28)
    txt("按行找出问题",825,465,31,sea,true)
    for (k,row) in [("封面","找到本地图片"),("山径","找不到文件，检查路径"),("日落","地址为空，补上图片路径")].enumerated() {
        let y = 375-k*87
        box(824,y-5,121,56,k==0 ? mint : warn,16)
        txt(row.0,851,y,33,ink,true)
        txt(row.1,979,y,36,ink,true,1490)
    }
}
try card(2,"同一张图，究竟要改哪一行？","1.2.0    /    区分正文用图与链接定义") {
    box(86,151,1428,392,paper,28)
    txt("正文用图位置",135,464,29,sea,true)
    txt("本地图片",590,464,29,sea,true)
    txt("修改地址的位置",992,464,29,sea,true)
    let rows = [("第 3、5 行","江 面.png","第 3、5 行直接替换"),
                ("第 4 行","boat.png","第 4 行直接替换"),
                ("第 6 行","boat.png","只改第 8 行的定义")]
    for (k,row) in rows.enumerated() {
        let y = 368-k*92
        box(132,y+77,1326,2,0xD2E0D8)
        txt(row.0,134,y,37,ink,true,576)
        txt(row.1,590,y,37,sea,false,957)
        box(960,y,8,43,k==2 ? accent : 0x34B987,4)
        txt(row.2,992,y,37,ink,true,1498)
    }
}
try card(3,"先看替换效果，确认后再另存","按相对路径或序号匹配    /    不上传图片") {
    box(86,151,871,392,paper,28)
    txt("替换预览    /    封面",132,464,31,sea,true)
    txt("cover.jpg",131,365,52,ink,true,940)
    txt("↓",136,284,46,sea,true)
    txt("https://img.example.com/cover.jpg",132,205,43,ink,true,928)
    box(982,151,532,392,mint,28)
    txt("确认后",1026,464,31,ink,true)
    txt("另存新稿",1020,324,76,ink,true,1495)
    txt("原文和本地图片保持不变",1026,210,34,ink,false,1495)
}
