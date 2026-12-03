import SwiftUI
import SceneKit
import CoreMotion

// 3D-версия: SceneKit, тело из примитивов, грудь — пружины-демпферы в 3D
final class Scene3D: NSObject, ObservableObject, SCNSceneRendererDelegate {
    let scene = SCNScene()
    let root = SCNNode()
    var chest: [SCNNode] = []
    var rest: [SCNVector3] = []
    var off = [SIMD3<Float>](repeating: .zero, count: 2)
    var vel = [SIMD3<Float>](repeating: .zero, count: 2)
    let k: [Float] = [180, 165], damp: [Float] = [7, 6.5]
    var bodyPos = SIMD3<Float>.zero, bodyVel = SIMD3<Float>.zero, lastVel = SIMD3<Float>.zero
    var drag: SIMD3<Float>?
    var tilt = SIMD3<Float>.zero
    var lastT: TimeInterval = 0
    @Published var score = 0
    let motion = CMMotionManager()

    override init() {
        super.init()
        let skin = mat(UIColor(red: 1, green: 0.86, blue: 0.78, alpha: 1))
        let top = mat(UIColor(red: 0.3, green: 0.4, blue: 0.9, alpha: 1))
        let hair = mat(UIColor(red: 0.95, green: 0.45, blue: 0.7, alpha: 1))
        let dark = mat(.darkGray)
        func add(_ g: SCNGeometry, _ m: SCNMaterial, _ p: SCNVector3, _ s: SCNVector3 = SCNVector3(1,1,1)) -> SCNNode {
            g.materials = [m]; let n = SCNNode(geometry: g); n.position = p; n.scale = s; root.addChildNode(n); return n
        }
        _ = add(SCNCapsule(capRadius: 0.32, height: 1.3), top, SCNVector3(0, 0.6, 0), SCNVector3(1, 1, 0.75))   // торс
        _ = add(SCNCone(topRadius: 0.3, bottomRadius: 0.55, height: 0.5), dark, SCNVector3(0, -0.1, 0))         // юбка
        for x: Float in [-0.15, 0.15] { _ = add(SCNCapsule(capRadius: 0.09, height: 1.1), skin, SCNVector3(x, -0.8, 0)) }
        for x: Float in [-0.45, 0.45] { _ = add(SCNCapsule(capRadius: 0.08, height: 0.9), skin, SCNVector3(x, 0.65, 0)) }
        _ = add(SCNCylinder(radius: 0.08, height: 0.2), skin, SCNVector3(0, 1.3, 0))                           // шея
        let head = add(SCNSphere(radius: 0.32), skin, SCNVector3(0, 1.6, 0.02), SCNVector3(1, 1.08, 1))
        _ = add(SCNSphere(radius: 0.36), hair, SCNVector3(0, 1.66, -0.08), SCNVector3(1.05, 1.05, 0.95))        // волосы
        _ = add(SCNCapsule(capRadius: 0.2, height: 0.9), hair, SCNVector3(0, 1.3, -0.22))                      // хвост сзади
        for x: Float in [-0.11, 0.11] {                                                                         // глаза
            _ = add(SCNSphere(radius: 0.065), mat(.purple), SCNVector3(x, 1.62, 0.3), SCNVector3(1, 1.3, 0.5))
            _ = add(SCNSphere(radius: 0.022), mat(.white), SCNVector3(x - 0.02, 1.65, 0.33))
        }
        for x: Float in [-0.15, 0.15] {                                                                         // грудь (в топе)
            let p = SCNVector3(x, 0.85, 0.2)
            chest.append(add(SCNSphere(radius: 0.17), top, p, SCNVector3(1, 0.95, 0.9))); rest.append(p)
        }
        scene.rootNode.addChildNode(root)
        let floor = SCNNode(geometry: SCNFloor()); floor.position.y = -1.35
        floor.geometry?.materials = [mat(UIColor(red: 0.9, green: 0.75, blue: 0.9, alpha: 1))]
        scene.rootNode.addChildNode(floor)
        let cam = SCNNode(); cam.camera = SCNCamera(); cam.position = SCNVector3(0, 0.7, 4.2)
        scene.rootNode.addChildNode(cam)
        let light = SCNNode(); light.light = SCNLight(); light.light?.type = .directional
        light.light?.castsShadow = true; light.eulerAngles = SCNVector3(-0.8, 0.5, 0)
        scene.rootNode.addChildNode(light)
        let amb = SCNNode(); amb.light = SCNLight(); amb.light?.type = .ambient; amb.light?.intensity = 400
        scene.rootNode.addChildNode(amb)
        scene.background.contents = UIColor(red: 0.98, green: 0.85, blue: 0.95, alpha: 1)

        if motion.isAccelerometerAvailable {
            motion.accelerometerUpdateInterval = 1/60
            motion.startAccelerometerUpdates(to: .main) { [weak self] d, _ in
                guard let a = d?.acceleration else { return }
                self?.tilt = SIMD3(Float(a.x), Float(a.y) + 1, Float(a.z)) * 40   // гравитацию по Y вычитаем
            }
        }
    }

    func mat(_ c: UIColor) -> SCNMaterial {
        let m = SCNMaterial(); m.diffuse.contents = c; m.lightingModel = .physicallyBased; m.roughness.contents = 0.6; return m
    }

    func renderer(_ r: SCNSceneRenderer, updateAtTime t: TimeInterval) {
        let dt = Float(min(1/30, lastT == 0 ? 1/60 : t - lastT)); lastT = t
        let target = drag ?? .zero
        let kb: Float = drag == nil ? 40 : 300
        bodyVel += (kb * (target - bodyPos) - 9 * bodyVel) * dt
        bodyPos += bodyVel * dt
        let accel = (bodyVel - lastVel) / dt + tilt; lastVel = bodyVel
        var energy: Float = 0
        for i in 0..<2 {
            vel[i] += (-k[i] * off[i] - damp[i] * vel[i] - accel * 0.04) * dt
            off[i] += vel[i] * dt
            off[i] = simd_clamp(off[i], SIMD3(repeating: -0.12), SIMD3(repeating: 0.12))
            energy += simd_length(vel[i])
        }
        DispatchQueue.main.async { [self] in
            root.position = SCNVector3(bodyPos.x, bodyPos.y, 0)
            root.eulerAngles.z = -bodyVel.x * 0.03
            for i in 0..<2 {
                let o = off[i]
                chest[i].position = SCNVector3(rest[i].x + o.x * 0.6, rest[i].y + o.y, rest[i].z + o.z * 0.5)
                chest[i].scale = SCNVector3(1 - o.y, 0.95 + o.y * 1.5, 0.9)   // сжатие/растяжение
            }
            if energy > 1.5 { score += Int(energy) }
        }
    }
}

struct Game3DView: View {
    @StateObject var s = Scene3D()
    var body: some View {
        SceneView(scene: s.scene, options: [], delegate: s)
            .gesture(DragGesture()
                .onChanged { s.drag = SIMD3(Float($0.translation.width) / 150, Float(-$0.translation.height) / 150, 0) }
                .onEnded { _ in s.drag = nil })
            .overlay(alignment: .top) {
                VStack {
                    Text("Очки: \(s.score)").font(.largeTitle.bold())
                    Text("Тяни пальцем или тряси телефон").font(.footnote)
                }.padding(.top, 50).foregroundStyle(.purple)
            }
            .ignoresSafeArea()
    }
}
