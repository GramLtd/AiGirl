import SwiftUI
import CoreMotion

@main
struct BounceGirlApp: App {
    var body: some Scene { WindowGroup {
        TabView {
            ModelGameView().tabItem { Label("Модели", systemImage: "person.fill") }
            Game3DView().tabItem { Label("3D", systemImage: "cube") }
            GameView().tabItem { Label("2D", systemImage: "square") }
        }
    } }
}

// Пружина-демпфер для одной точки (soft-body "jiggle")
struct Spring {
    var pos = CGVector.zero, vel = CGVector.zero
    let k: CGFloat, damping: CGFloat
    mutating func step(anchorAccel a: CGVector, dt: CGFloat) {
        // сила пружины к нулю + инерция от ускорения тела
        let fx = -k * pos.dx - damping * vel.dx - a.dx
        let fy = -k * pos.dy - damping * vel.dy - a.dy
        vel.dx += fx * dt; vel.dy += fy * dt
        pos.dx += vel.dx * dt; pos.dy += vel.dy * dt
        pos.dx = max(-40, min(40, pos.dx)); pos.dy = max(-40, min(40, pos.dy))
    }
}

final class Game: ObservableObject {
    @Published var body = CGPoint(x: 0, y: 0)   // смещение персонажа
    @Published var left = Spring(k: 180, damping: 7)
    @Published var right = Spring(k: 165, damping: 6.5)
    @Published var score = 0
    @Published var timeLeft: Double = 30
    var bodyVel = CGVector.zero, lastBodyVel = CGVector.zero
    var dragTarget: CGPoint?
    let motion = CMMotionManager()
    var tilt = CGVector.zero

    init() {
        if motion.isAccelerometerAvailable {
            motion.accelerometerUpdateInterval = 1/60
            motion.startAccelerometerUpdates(to: .main) { [weak self] d, _ in
                guard let a = d?.acceleration else { return }
                self?.tilt = CGVector(dx: a.x * 900, dy: -a.y * 900)
            }
        }
    }

    func tick(dt: CGFloat) {
        // тело тянется к пальцу или возвращается в центр
        let target = dragTarget ?? .zero
        let k: CGFloat = dragTarget == nil ? 60 : 400
        bodyVel.dx += (k * (target.x - body.x) - 10 * bodyVel.dx) * dt
        bodyVel.dy += (k * (target.y - body.y) - 10 * bodyVel.dy) * dt
        body.x += bodyVel.dx * dt; body.y += bodyVel.dy * dt
        let accel = CGVector(dx: (bodyVel.dx - lastBodyVel.dx) / dt + tilt.dx,
                             dy: (bodyVel.dy - lastBodyVel.dy) / dt + tilt.dy)
        lastBodyVel = bodyVel
        left.step(anchorAccel: accel, dt: dt)
        right.step(anchorAccel: accel, dt: dt)
        if timeLeft > 0 {
            timeLeft = max(0, timeLeft - Double(dt))
            let energy = hypot(left.vel.dx, left.vel.dy) + hypot(right.vel.dx, right.vel.dy)
            if energy > 300 { score += Int(energy / 300) }
        }
    }
    func restart() { score = 0; timeLeft = 30 }
}

struct GameView: View {
    @StateObject var g = Game()
    var body: some View {
        TimelineView(.animation) { tl in
            Canvas { ctx, size in
                let c = CGPoint(x: size.width/2 + g.body.x, y: size.height*0.45 + g.body.y)
                drawGirl(ctx, c)
            }
            .onChange(of: tl.date) { _ in g.tick(dt: 1/60) }
        }
        .background(LinearGradient(colors: [.pink.opacity(0.35), .purple.opacity(0.4)],
                                   startPoint: .top, endPoint: .bottom))
        .gesture(DragGesture()
            .onChanged { g.dragTarget = CGPoint(x: $0.translation.width, y: $0.translation.height) }
            .onEnded { _ in g.dragTarget = nil })
        .overlay(alignment: .top) {
            VStack {
                Text("Очки: \(g.score)").font(.largeTitle.bold())
                Text(g.timeLeft > 0 ? String(format: "%.1f c", g.timeLeft) : "Время вышло!")
                if g.timeLeft == 0 { Button("Ещё раз") { g.restart() }.buttonStyle(.borderedProminent) }
                Text("Тряси телефон или тяни персонажа").font(.footnote)
            }.padding(.top, 50).foregroundStyle(.white)
        }
        .ignoresSafeArea()
    }

    func drawGirl(_ ctx: GraphicsContext, _ c: CGPoint) {
        let skin = Color(red: 1, green: 0.88, blue: 0.8)
        let hair = Color(red: 0.95, green: 0.45, blue: 0.7)
        let top = Color(red: 0.3, green: 0.4, blue: 0.9)
        func ell(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) -> Path {
            Path(ellipseIn: CGRect(x: c.x + x - w/2, y: c.y + y - h/2, width: w, height: h))
        }
        // волосы сзади
        ctx.fill(Path(roundedRect: CGRect(x: c.x-80, y: c.y-210, width: 160, height: 230), cornerRadius: 70), with: .color(hair))
        // ноги и юбка
        ctx.fill(Path(CGRect(x: c.x-40, y: c.y+150, width: 28, height: 150)), with: .color(skin))
        ctx.fill(Path(CGRect(x: c.x+12, y: c.y+150, width: 28, height: 150)), with: .color(skin))
        var skirt = Path(); skirt.move(to: CGPoint(x: c.x-55, y: c.y+90))
        skirt.addLine(to: CGPoint(x: c.x+55, y: c.y+90)); skirt.addLine(to: CGPoint(x: c.x+85, y: c.y+190))
        skirt.addLine(to: CGPoint(x: c.x-85, y: c.y+190)); skirt.closeSubpath()
        ctx.fill(skirt, with: .color(.black.opacity(0.8)))
        // шея, торс, руки
        ctx.fill(Path(CGRect(x: c.x-12, y: c.y-90, width: 24, height: 30)), with: .color(skin))
        ctx.fill(Path(roundedRect: CGRect(x: c.x-60, y: c.y-65, width: 120, height: 160), cornerRadius: 35), with: .color(top))
        ctx.fill(Path(roundedRect: CGRect(x: c.x-82, y: c.y-55, width: 24, height: 140), cornerRadius: 12), with: .color(skin))
        ctx.fill(Path(roundedRect: CGRect(x: c.x+58, y: c.y-55, width: 24, height: 140), cornerRadius: 12), with: .color(skin))
        // грудь с физикой (в одежде)
        let l = g.left.pos, r = g.right.pos
        let ls = 1 + l.dy / 200, rs = 1 + r.dy / 200
        ctx.fill(ell(-27 + l.dx*0.6, -15 + l.dy, 58 / ls, 54 * ls), with: .color(top))
        ctx.fill(ell( 27 + r.dx*0.6, -15 + r.dy, 58 / rs, 54 * rs), with: .color(top))
        ctx.fill(ell(-34 + l.dx*0.6, -27 + l.dy, 16, 10), with: .color(.white.opacity(0.25)))
        ctx.fill(ell( 20 + r.dx*0.6, -27 + r.dy, 16, 10), with: .color(.white.opacity(0.25)))
        // голова
        ctx.fill(ell(0, -145, 120, 130), with: .color(skin))
        ctx.fill(ell(0, -195, 135, 60), with: .color(hair))           // чёлка
        ctx.fill(ell(-24, -140, 26, 34), with: .color(.purple))        // глаза
        ctx.fill(ell( 24, -140, 26, 34), with: .color(.purple))
        ctx.fill(ell(-28, -147, 9, 11), with: .color(.white))
        ctx.fill(ell( 20, -147, 9, 11), with: .color(.white))
        ctx.fill(ell(-40, -118, 18, 8), with: .color(.pink.opacity(0.5))) // румянец
        ctx.fill(ell( 40, -118, 18, 8), with: .color(.pink.opacity(0.5)))
        var mouth = Path(); mouth.addArc(center: CGPoint(x: c.x, y: c.y-112), radius: 9,
                                         startAngle: .degrees(20), endAngle: .degrees(160), clockwise: false)
        ctx.stroke(mouth, with: .color(.red.opacity(0.7)), lineWidth: 3)
    }
}
