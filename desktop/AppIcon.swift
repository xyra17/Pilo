import AppKit

// Compose the Dock icon in points so every size follows the same safe area.
let args = CommandLine.arguments
guard args.count == 3, let mascot = NSImage(contentsOfFile: args[1]) else { exit(2) }
let target = URL(fileURLWithPath: args[2], isDirectory: true)
try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
for size in [16, 32, 128, 256, 512] {
  for factor in [1, 2] {
    let pixels = size * factor
    let rep = NSBitmapImageRep(
      bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
      bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
      colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    rep.size = NSSize(width: 1024, height: 1024)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSGraphicsContext.current?.imageInterpolation = .high
    let tile = NSBezierPath(
      roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 186, yRadius: 186)
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowColor = NSColor.black.withAlphaComponent(0.28)
    shadow.shadowBlurRadius = 27
    shadow.shadowOffset = NSSize(width: 0, height: -15)
    shadow.set()
    NSColor.white.setFill()
    tile.fill()
    NSGraphicsContext.restoreGraphicsState()
    tile.addClip()
    let day = NSColor(srgbRed: 0.87, green: 0.87, blue: 1, alpha: 1)
    let dusk = NSColor(srgbRed: 0.55, green: 0.51, blue: 0.92, alpha: 1)
    NSGradient(starting: day, ending: dusk)!.draw(in: tile, angle: -65)
    let height: CGFloat = pixels <= 64 ? 1250 : 1160
    mascot.draw(in: NSRect(x: 512 - height, y: 900 - height, width: height * 2, height: height))
    NSColor.white.withAlphaComponent(0.45).setStroke()
    tile.lineWidth = 8
    tile.stroke()
    NSGraphicsContext.restoreGraphicsState()
    let key = "icon_\(size)x\(size)" + (factor == 2 ? "@2x" : "") + ".png"
    try rep.representation(using: .png, properties: [:])!.write(
      to: target.appendingPathComponent(key))
  }
}
