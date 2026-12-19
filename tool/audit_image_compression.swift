import Foundation
import CoreGraphics
import ImageIO

var failures = 0
for path in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: path)
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let mediaType = CGImageSourceGetType(source),
          CGImageSourceGetCount(source) > 0 else {
        print("FAIL \(path) — ImageIO could not open the file")
        failures += 1
        continue
    }

    var sizes: [String] = []
    for frame in 0..<CGImageSourceGetCount(source) {
        guard let image = CGImageSourceCreateImageAtIndex(source, frame, nil),
              let context = CGContext(data: nil, width: image.width, height: image.height,
                                      bitsPerComponent: 8, bytesPerRow: 0,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
            failures += 1
            continue
        }
        context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        sizes.append("\(image.width)×\(image.height)")
    }
    print("\(sizes.count == CGImageSourceGetCount(source) ? "PASS" : "FAIL") \(mediaType) \(sizes.joined(separator: ", ")) \(url.deletingLastPathComponent().lastPathComponent)/\(url.lastPathComponent)")
}
exit(failures == 0 ? 0 : 1)
