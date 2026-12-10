// Draws the application icon: the site's mark (three amber bars, the strata) on the dark rounded square.
// Usage: swift make_icon.swift <folder.iconset>     then: iconutil -c icns <folder.iconset>
// Everything is drawn as vectors at each size, so the small sizes are not blurred copies of the large one.
import AppKit

func squircle(in rect: CGRect) -> CGPath {
    // The rounded square of macOS icons: straight sides, and corners whose curvature starts gradually (a plain rounded
    // rectangle looks pinched beside the system's icons). Corner radius 185.4 on the 824 square, as in Apple's template;
    // each corner is three cubic curves with the widely used constants for this shape.
    let r = rect.width * 185.4 / 824
    let a: CGFloat = 1.528665, b: CGFloat = 1.08849296, c: CGFloat = 0.86840694, d: CGFloat = 0.63149379
    let e: CGFloat = 0.07491139, f: CGFloat = 0.37282383, g: CGFloat = 0.16905956
    let x0 = rect.minX, x1 = rect.maxX, y0 = rect.minY, y1 = rect.maxY
    func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: x, y: y) }
    let p = CGMutablePath()
    p.move(to: pt(x0 + a * r, y0))
    p.addLine(to: pt(x1 - a * r, y0))
    p.addCurve(to: pt(x1 - d * r, y0 + e * r), control1: pt(x1 - b * r, y0), control2: pt(x1 - c * r, y0))
    p.addCurve(to: pt(x1 - e * r, y0 + d * r), control1: pt(x1 - f * r, y0 + g * r), control2: pt(x1 - g * r, y0 + f * r))
    p.addCurve(to: pt(x1, y0 + a * r), control1: pt(x1, y0 + c * r), control2: pt(x1, y0 + b * r))
    p.addLine(to: pt(x1, y1 - a * r))
    p.addCurve(to: pt(x1 - e * r, y1 - d * r), control1: pt(x1, y1 - b * r), control2: pt(x1, y1 - c * r))
    p.addCurve(to: pt(x1 - d * r, y1 - e * r), control1: pt(x1 - g * r, y1 - f * r), control2: pt(x1 - f * r, y1 - g * r))
    p.addCurve(to: pt(x1 - a * r, y1), control1: pt(x1 - c * r, y1), control2: pt(x1 - b * r, y1))
    p.addLine(to: pt(x0 + a * r, y1))
    p.addCurve(to: pt(x0 + d * r, y1 - e * r), control1: pt(x0 + b * r, y1), control2: pt(x0 + c * r, y1))
    p.addCurve(to: pt(x0 + e * r, y1 - d * r), control1: pt(x0 + f * r, y1 - g * r), control2: pt(x0 + g * r, y1 - f * r))
    p.addCurve(to: pt(x0, y1 - a * r), control1: pt(x0, y1 - c * r), control2: pt(x0, y1 - b * r))
    p.addLine(to: pt(x0, y0 + a * r))
    p.addCurve(to: pt(x0 + e * r, y0 + d * r), control1: pt(x0, y0 + b * r), control2: pt(x0, y0 + c * r))
    p.addCurve(to: pt(x0 + d * r, y0 + e * r), control1: pt(x0 + g * r, y0 + f * r), control2: pt(x0 + f * r, y0 + g * r))
    p.addCurve(to: pt(x0 + a * r, y0), control1: pt(x0 + c * r, y0), control2: pt(x0 + b * r, y0))
    p.closeSubpath()
    return p
}

func rgb(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(srgbRed: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255, blue: CGFloat(hex & 0xff) / 255, alpha: alpha)
}

func icon(pixels: Int) -> Data {
    let s = CGFloat(pixels)
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    let ctx = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8, bytesPerRow: 0, space: space,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.interpolationQuality = .high
    ctx.setShouldAntialias(true)
    let u = s / 1024  // the icon is designed on a 1024 grid: an 824 square with 100 of margin, as macOS icons are
    let box = CGRect(x: 100 * u, y: 100 * u, width: 824 * u, height: 824 * u)
    let shape = squircle(in: box)

    // the square, with the soft shadow macOS icons carry
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -12 * u), blur: 24 * u, color: CGColor(gray: 0, alpha: 0.38))
    ctx.addPath(shape)
    ctx.setFillColor(rgb(0x0b0e13))
    ctx.fillPath()
    ctx.restoreGState()

    // its surface: a quiet vertical gradient, lighter at the top
    ctx.saveGState()
    ctx.addPath(shape)
    ctx.clip()
    let surface = CGGradient(colorsSpace: space, colors: [rgb(0x1b2330), rgb(0x10151d), rgb(0x0a0d12)] as CFArray, locations: [0, 0.55, 1])!
    ctx.drawLinearGradient(surface, start: CGPoint(x: 0, y: box.maxY), end: CGPoint(x: 0, y: box.minY), options: [])
    // a faint glow behind the mark, so the amber sits in light and not on a flat plate
    let glow = CGGradient(colorsSpace: space, colors: [rgb(0xe8a33d, 0.13), rgb(0xe8a33d, 0)] as CFArray, locations: [0, 1])!
    ctx.drawRadialGradient(glow, startCenter: CGPoint(x: box.midX - 60 * u, y: box.midY - 40 * u), startRadius: 0,
                           endCenter: CGPoint(x: box.midX - 60 * u, y: box.midY - 40 * u), endRadius: 470 * u, options: [])
    ctx.restoreGState()

    // the mark: three bars, the shortest on top (the favicon's M6 22h20 M6 16h14 M6 10h8, stroke 3, on a 32 grid)
    let g = box.width / 32
    let thick = 3.1 * g
    let radius = 0.42 * g
    let left = box.minX + 5.6 * g
    let bars: [(y: CGFloat, length: CGFloat, top: UInt32, bottom: UInt32)] = [
        (10.0, 9.6, 0xf6c06a, 0xeeac48),   // top layer: the lightest
        (16.0, 15.2, 0xeeac48, 0xe39a33),
        (22.0, 20.8, 0xe39a33, 0xd0862a),   // bottom layer: the deepest
    ]
    for bar in bars {
        let cy = box.maxY - bar.y * g  // the favicon's y runs downward
        let rect = CGRect(x: left, y: cy - thick / 2, width: bar.length * g, height: thick)
        let path = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -3 * u), blur: 10 * u, color: CGColor(gray: 0, alpha: 0.45))
        ctx.addPath(path)
        ctx.setFillColor(rgb(bar.bottom))
        ctx.fillPath()
        ctx.restoreGState()
        ctx.saveGState()
        ctx.addPath(path)
        ctx.clip()
        let fill = CGGradient(colorsSpace: space, colors: [rgb(bar.top), rgb(bar.bottom)] as CFArray, locations: [0, 1])!
        ctx.drawLinearGradient(fill, start: CGPoint(x: 0, y: rect.maxY), end: CGPoint(x: 0, y: rect.minY), options: [])
        ctx.restoreGState()
    }

    // a hairline of light along the upper edge of the square
    ctx.saveGState()
    ctx.addPath(shape)
    ctx.clip()
    let edge = CGGradient(colorsSpace: space, colors: [CGColor(gray: 1, alpha: 0.16), CGColor(gray: 1, alpha: 0)] as CFArray, locations: [0, 1])!
    ctx.addPath(shape)
    ctx.setLineWidth(max(3 * u, 1))
    ctx.replacePathWithStrokedPath()
    ctx.clip()
    ctx.drawLinearGradient(edge, start: CGPoint(x: 0, y: box.maxY), end: CGPoint(x: 0, y: box.midY), options: [])
    ctx.restoreGState()

    let rep = NSBitmapImageRep(cgImage: ctx.makeImage()!)
    rep.size = NSSize(width: pixels, height: pixels)
    return rep.representation(using: .png, properties: [:])!
}

let args = CommandLine.arguments
guard args.count == 2 else {
    FileHandle.standardError.write("usage: make_icon.swift <folder.iconset>\n".data(using: .utf8)!)
    exit(2)
}
let out = URL(fileURLWithPath: args[1], isDirectory: true)
try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
let sizes: [(name: String, pixels: Int)] = [
    ("icon_16x16", 16), ("icon_16x16@2x", 32), ("icon_32x32", 32), ("icon_32x32@2x", 64),
    ("icon_128x128", 128), ("icon_128x128@2x", 256), ("icon_256x256", 256), ("icon_256x256@2x", 512),
    ("icon_512x512", 512), ("icon_512x512@2x", 1024),
]
for item in sizes {
    try icon(pixels: item.pixels).write(to: out.appendingPathComponent(item.name + ".png"))
}
