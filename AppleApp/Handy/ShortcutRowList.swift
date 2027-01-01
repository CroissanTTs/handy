#if os(iOS)
import SwiftUI
import UIKit

/// Own the long press rather than relying on SwiftUI List edit mode. Movement
/// stays in this collection, so no keyboard data is offered to other apps.
struct MobileShortcutList: UIViewRepresentable {
    let rows: [SavedShortcut]
    let palette: HandyPalette
    let edit: (SavedShortcut) -> Void
    let remove: (SavedShortcut) -> Void
    let move: (Int, Int, [SavedShortcut]) -> Bool
    @Environment(\.scenePhase) private var phase

    init(rows: [SavedShortcut], palette: HandyPalette, edit: @escaping (SavedShortcut) -> Void,
         remove: @escaping (SavedShortcut) -> Void, move: @escaping (Int, Int, [SavedShortcut]) -> Bool) {
        self.rows = rows
        self.palette = palette
        self.edit = edit
        self.remove = remove
        self.move = move
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> UICollectionView {
        let delegate = context.coordinator
        var config = UICollectionLayoutListConfiguration(appearance: .plain)
        config.backgroundColor = .clear
        config.trailingSwipeActionsConfigurationProvider = { [weak delegate] in delegate?.actions(at: $0) }
        let list = UICollectionView(frame: .zero, collectionViewLayout: UICollectionViewCompositionalLayout.list(using: config))
        list.contentInsetAdjustmentBehavior = .never
        list.backgroundColor = .clear
        list.dragInteractionEnabled = false
        list.register(ShortcutCell.self, forCellWithReuseIdentifier: "shortcut")
        list.dataSource = delegate
        list.delegate = delegate
        let press = UILongPressGestureRecognizer(target: delegate, action: #selector(Coordinator.hold(_:)))
        press.minimumPressDuration = 0.35
        press.allowableMovement = 12
        press.delegate = delegate
        list.addGestureRecognizer(press)
        delegate.list = list
        return list
    }

    func updateUIView(_ list: UICollectionView, context: Context) {
        let coordinator = context.coordinator
        let reload = coordinator.items != rows || coordinator.owner.palette.scheme != palette.scheme
        if reload || phase != .active { coordinator.cancelMovement() }
        coordinator.owner = self
        if reload {
            coordinator.items = rows
            list.reloadData()
        }
    }

    static func dismantleUIView(_ list: UICollectionView, coordinator: Coordinator) {
        coordinator.cancelMovement()
    }

    @MainActor
    final class Coordinator: NSObject, UICollectionViewDelegate, UICollectionViewDataSource, UIGestureRecognizerDelegate {
        var owner: MobileShortcutList
        var items: [SavedShortcut]
        weak var list: UICollectionView?
        private var liftOffset: CGFloat?

        init(_ owner: MobileShortcutList) {
            self.owner = owner
            items = owner.rows
        }

        func collectionView(_ collectionView: UICollectionView, numberOfItemsInSection section: Int) -> Int {
            items.count
        }

        func collectionView(_ collectionView: UICollectionView, cellForItemAt indexPath: IndexPath) -> UICollectionViewCell {
            let cell = collectionView.dequeueReusableCell(withReuseIdentifier: "shortcut", for: indexPath) as! ShortcutCell
            let item = items[indexPath.item]
            cell.apply(item, palette: owner.palette, reorderable: items.count > 1)
            var actions = [UIAccessibilityCustomAction]()
            for (label, delta) in [("上移", -1), ("下移", 1)] where items.indices.contains(indexPath.item + delta) {
                actions.append(UIAccessibilityCustomAction(name: label) { [weak self] _ in
                    guard let self, self.liftOffset == nil, let row = self.items.firstIndex(of: item),
                          self.items.indices.contains(row + delta) else { return false }
                    return self.owner.move(row, row + delta, self.items)
                })
            }
            actions.append(UIAccessibilityCustomAction(name: "删除") { [weak self] _ in
                guard let self, self.liftOffset == nil, self.items.contains(item) else { return false }
                self.owner.remove(item)
                return true
            })
            cell.contentView.accessibilityCustomActions = actions
            return cell
        }

        func collectionView(_ collectionView: UICollectionView, didSelectItemAt indexPath: IndexPath) {
            collectionView.deselectItem(at: indexPath, animated: false)
            guard liftOffset == nil, items.indices.contains(indexPath.item) else { return }
            owner.edit(items[indexPath.item])
        }

        func actions(at indexPath: IndexPath) -> UISwipeActionsConfiguration? {
            guard liftOffset == nil, items.indices.contains(indexPath.item) else { return nil }
            let item = items[indexPath.item]
            let delete = UIContextualAction(style: .destructive, title: "删除") { [weak self] _, _, done in
                guard let self, self.liftOffset == nil, self.items.contains(item) else { return done(false) }
                self.owner.remove(item)
                done(true)
            }
            delete.image = UIImage(systemName: "trash")
            return UISwipeActionsConfiguration(actions: [delete])
        }

        func gestureRecognizerShouldBegin(_ recognizer: UIGestureRecognizer) -> Bool {
            guard items.count > 1, let list, !list.isDragging, !list.isDecelerating else { return false }
            return list.indexPathForItem(at: recognizer.location(in: list)) != nil
        }

        @objc func hold(_ gesture: UILongPressGestureRecognizer) {
            guard let list else { return }
            track(gesture.state, at: gesture.location(in: list))
        }

        func track(_ state: UIGestureRecognizer.State, at point: CGPoint) {
            guard let list else { return }
            switch state {
            case .began:
                guard liftOffset == nil, items.count > 1, let index = list.indexPathForItem(at: point),
                      items.indices.contains(index.item), let cell = list.cellForItem(at: index),
                      list.beginInteractiveMovementForItem(at: index) else { return }
                liftOffset = cell.center.y - point.y
            case .changed:
                guard let liftOffset else { return }
                list.updateInteractiveMovementTargetPosition(CGPoint(x: list.bounds.midX, y: point.y + liftOffset))
            case .ended:
                guard liftOffset != nil else { return }
                list.endInteractiveMovement()
                liftOffset = nil
            case .failed, .cancelled: cancelMovement()
            default: break
            }
        }

        func cancelMovement() {
            guard liftOffset != nil else { return }
            liftOffset = nil
            list?.cancelInteractiveMovement()
        }

        func collectionView(_ collectionView: UICollectionView, canMoveItemAt indexPath: IndexPath) -> Bool {
            items.count > 1 && items.indices.contains(indexPath.item)
        }

        func collectionView(_ collectionView: UICollectionView, moveItemAt source: IndexPath, to destination: IndexPath) {
            let from = source.item, to = destination.item
            guard from != to else { return }
            guard items.indices.contains(from), items.indices.contains(to),
                  items == owner.rows, owner.move(from, to, items) else {
                DispatchQueue.main.async { [weak collectionView] in collectionView?.reloadData() }
                return
            }
            let moved = items.remove(at: from)
            items.insert(moved, at: to)
            // The collection must finish the interactive move before a second
            // update. Rebuild the boundary-specific VoiceOver actions then.
            DispatchQueue.main.async { [weak collectionView] in
                guard let collectionView else { return }
                collectionView.reconfigureItems(at: collectionView.indexPathsForVisibleItems)
            }
        }
    }
}


private final class ShortcutCell: UICollectionViewListCell {
    private let icon = UIImageView()
    private let title = UILabel()
    private let mapping = UILabel()
    private let detail = UIImageView(image: UIImage(systemName: "chevron.right",
                                    withConfiguration: UIImage.SymbolConfiguration(pointSize: 13, weight: .semibold)))

    override init(frame: CGRect) {
        super.init(frame: frame)
        icon.contentMode = .center
        icon.layer.cornerRadius = 10
        icon.preferredSymbolConfiguration = UIImage.SymbolConfiguration(pointSize: 18, weight: .medium)
        title.numberOfLines = 0
        mapping.numberOfLines = 0
        title.adjustsFontForContentSizeCategory = true
        mapping.adjustsFontForContentSizeCategory = true
        let labels = UIStackView(arrangedSubviews: [title, mapping])
        labels.axis = .vertical
        labels.spacing = 5
        detail.setContentCompressionResistancePriority(.required, for: .horizontal)
        detail.setContentHuggingPriority(.required, for: .horizontal)
        let row = UIStackView(arrangedSubviews: [icon, labels, detail])
        row.spacing = 12
        row.alignment = .center
        row.translatesAutoresizingMaskIntoConstraints = false
        contentView.addSubview(row)
        let minimum = contentView.heightAnchor.constraint(greaterThanOrEqualToConstant: 70)
        minimum.priority = .defaultHigh
        NSLayoutConstraint.activate([
            minimum, icon.widthAnchor.constraint(equalToConstant: 38), icon.heightAnchor.constraint(equalToConstant: 38),
            row.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 18),
            row.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -16),
            row.centerYAnchor.constraint(equalTo: contentView.centerYAnchor),
            row.topAnchor.constraint(greaterThanOrEqualTo: contentView.topAnchor, constant: 12)
        ])
        isAccessibilityElement = false
        contentView.isAccessibilityElement = true
        contentView.accessibilityTraits = .button
        contentView.accessibilityIdentifier = "chord.item"
    }

    required init?(coder: NSCoder) { nil }

    func apply(_ item: SavedShortcut, palette: HandyPalette, reorderable: Bool) {
        var background = UIBackgroundConfiguration.listPlainCell()
        background.backgroundColor = UIColor(palette.surface)
        backgroundConfiguration = background
        icon.backgroundColor = UIColor(palette.tint)
        icon.tintColor = UIColor(palette.accent)
        icon.image = item.buttonIcon?.image ?? UIImage(systemName: "keyboard")
        title.text = item.title
        title.textColor = UIColor(palette.ink)
        title.font = UIFontMetrics(forTextStyle: .body).scaledFont(for: .systemFont(ofSize: 17, weight: .semibold))
        mapping.text = item.mappingDetail
        mapping.isHidden = mapping.text == nil
        mapping.font = UIFontMetrics(forTextStyle: .subheadline).scaledFont(for: .monospacedSystemFont(ofSize: 15, weight: .regular))
        mapping.textColor = UIColor(palette.muted)
        detail.tintColor = UIColor(palette.muted)
        contentView.accessibilityLabel = [item.title, item.mappingDetail].compactMap { $0 }.joined(separator: "，")
        contentView.accessibilityHint = reorderable ? "轻点编辑，长按后上下拖动排序" : "轻点编辑"
        #if HANDY_ENTRY_CHECK && targetEnvironment(macCatalyst)
        accessibilityIdentifier = "fixture.chord.item." + item.id.uuidString
        #endif
    }
}
#endif
