import SwiftUI
import SceneKit
import CoreMotion
import GLTFKit2

// Загрузка VRM (.glb) моделей и пружинная физика на кости J_Sec_*_Bust1
struct ModelInfo: Hashable { let file: String; let title: String; let vrm0: Bool }
let models = [
    ModelInfo(file: "AvatarA", title: "Девушка A", vrm0: true),
    ModelInfo(file: "AvatarB", title: "Девушка B", vrm0: true),
    ModelInfo(file: "TwistSample", title: "Девушка C", vrm0: false),
]

final class ModelScene: NSObject, ObservableObject, SCNSceneRendererDelegate {
    let scene = SCNScene()
    let holder = SCNNode()
    var bones: [SCNNode] = [], restRot: [simd_quatf] = []
    var off = [SIMD2<Float>](repeating: .zero, count: 2), vel = [SIMD2<Float>](repeating: .zero, count: 2)
    var bodyPos = SIMD2<Float>.zero, bodyVel = SIMD2<Float>.zero, lastVel = SIMD2<Float>.zero
    var drag: SIMD2<Float>?, tilt = SIMD2<Float>.zero, lastT: TimeInterval = 0
    @Published var score = 0
    @Published var loading = false
    let motion = CMMotionManager()

    override init() {
        super.init()
        scene.rootNode.addChildNode(holder)
        scene.background.contents = UIColor(red: 0.98, green: 0.86, blue: 0.95, alpha: 1)
        let cam = SCNNode(); cam.camera = SCNCamera(); cam.camera?.fieldOfView = 30
        cam.position = SCNVector3(0, 1.25, 2.6); cam.look(at: SCNVector3(0, 1.05, 0))
        scene.rootNode.addChildNode(cam)
        let key = SCNNode(); key.light = SCNLight(); key.light?.type = .directional; key.light?.intensity = 900
        key.eulerAngles = SCNVector3(-0.6, 0.4, 0); scene.rootNode.addChildNode(key)
        let amb = SCNNode(); amb.light = SCNLight(); amb.light?.type = .ambient; amb.light?.intensity = 500
        scene.rootNode.addChildNode(amb)
        if motion.isAccelerometerAvailable {
            motion.accelerometerUpdateInterval = 1/60
            motion.startAccelerometerUpdates(to: .main) { [weak self] d, _ in
                guard let a = d?.acceleration else { return }
                self?.tilt = SIMD2(Float(a.x), Float(a.y) + 1) * 30
            }
        }
    }

    func load(_ m: ModelInfo) {
        guard let url = Bundle.main.url(forResource: m.file, withExtension: "glb") else { return }
        loading = true
        GLTFAsset.load(with: url, options: [:]) { _, status, asset, error, _ in
            guard status == .complete, let asset else { return }
            DispatchQueue.main.async { [self] in
                let src = GLTFSCNSceneSource(asset: asset)
                guard let s = src.defaultScene else { return }
                holder.childNodes.forEach { $0.removeFromParentNode() }
                let model = SCNNode()
                s.rootNode.childNodes.forEach { model.addChildNode($0) }
                if m.vrm0 { model.eulerAngles.y = .pi }   // VRM0 смотрит в -Z
                holder.addChildNode(model)
                bones = ["J_Sec_L_Bust1", "J_Sec_R_Bust1"].compactMap { model.childNode(withName: $0, recursively: true) }
                restRot = bones.map { $0.simdOrientation }
                off = off.map { _ in .zero }; vel = vel.map { _ in .zero }
                loading = false
            }
        }
    }

    func renderer(_ r: SCNSceneRenderer, updateAtTime t: TimeInterval) {
        let dt = Float(min(1/30, lastT == 0 ? 1/60 : t - lastT)); lastT = t
        let kb: Float = drag == nil ? 40 : 300
        bodyVel += (kb * ((drag ?? .zero) - bodyPos) - 9 * bodyVel) * dt
        bodyPos += bodyVel * dt
        let accel = (bodyVel - lastVel) / dt + tilt; lastVel = bodyVel
        let k: [Float] = [170, 155], c: [Float] = [6, 5.5]
        var energy: Float = 0
        for i in 0..<2 {
            vel[i] += (-k[i] * off[i] - c[i] * vel[i] - accel * 0.05) * dt
            off[i] += vel[i] * dt
            off[i] = simd_clamp(off[i], SIMD2(repeating: -0.35), SIMD2(repeating: 0.35))
            energy += simd_length(vel[i])
        }
        DispatchQueue.main.async { [self] in
            holder.position = SCNVector3(bodyPos.x, bodyPos.y, 0)
            holder.eulerAngles.z = -bodyVel.x * 0.05
            for (i, b) in bones.enumerated() {
                // вверх-вниз = поворот вокруг X, вбок = вокруг Y (в локальных осях кости)
                let q = simd_quatf(angle: -off[i].y, axis: [1, 0, 0]) * simd_quatf(angle: off[i].x, axis: [0, 1, 0])
                b.simdOrientation = restRot[i] * q
            }
            if energy > 2 { score += Int(energy) }
        }
    }
}

struct ModelGameView: View {
    @StateObject var s = ModelScene()
    @State var current = models[0]
    var body: some View {
        SceneView(scene: s.scene, options: [], delegate: s)
            .gesture(DragGesture()
                .onChanged { s.drag = SIMD2(Float($0.translation.width) / 300, Float(-$0.translation.height) / 300) }
                .onEnded { _ in s.drag = nil })
            .overlay(alignment: .top) {
                VStack(spacing: 8) {
                    Text("Очки: \(s.score)").font(.largeTitle.bold())
                    Picker("Модель", selection: $current) {
                        ForEach(models, id: \.self) { Text($0.title).tag($0) }
                    }.pickerStyle(.segmented).padding(.horizontal)
                    if s.loading { ProgressView() }
                    Text("Тяни пальцем или тряси телефон").font(.footnote)
                }.padding(.top, 50).foregroundStyle(.purple)
            }
            .onAppear { s.load(current) }
            .onChange(of: current) { s.load($0) }
            .ignoresSafeArea()
    }
}
