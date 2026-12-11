from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps


DEFAULT_ROOT = Path(r"C:/상품이미지/입점업체별")  # 실제 위치는 image_merge_targets.json의 root_folder로 지정
DEFAULT_CONFIG = Path(__file__).resolve().parent / "image_merge_targets.json"
OUTPUT_NAME = "상세이미지_세로합치기.jpg"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def natural_key(value: Path) -> list[object]:
    return [
        int(part) if part.isdigit() else part.casefold()
        for part in re.split(r"(\d+)", value.name)
    ]


def choose_vendor_folder() -> Path | None:
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="합칠 입점업체 폴더를 선택하세요",
            initialdir=str(DEFAULT_ROOT),
            mustexist=True,
        )
        root.destroy()
        return Path(selected) if selected else None
    except Exception as exc:
        print(f"폴더 선택 창을 열지 못했습니다: {exc}")
        return None


def collect_images(detail_folder: Path, output_path: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in detail_folder.iterdir()
            if path.is_file()
            and path.suffix.casefold() in IMAGE_EXTENSIONS
            and path.resolve() != output_path.resolve()
            and not path.name.startswith("상세이미지_세로합치기")
        ),
        key=natural_key,
    )


def merge_images(image_paths: list[Path], output_path: Path, quality: int) -> tuple[int, int]:
    sizes: list[tuple[int, int]] = []
    for image_path in image_paths:
        try:
            with Image.open(image_path) as image:
                image = ImageOps.exif_transpose(image)
                sizes.append(image.size)
        except Exception as exc:
            raise RuntimeError(f"원본 이미지 읽기 실패: {image_path} / {exc}") from exc

    target_width = max(width for width, _ in sizes)
    heights = [max(1, round(height * target_width / width)) for width, height in sizes]
    total_height = sum(heights)

    # JPEG 한 변의 최대 크기를 넘으면 전체 비율을 유지하여 축소합니다.
    if total_height > 65_000:
        ratio = 65_000 / total_height
        target_width = max(1, round(target_width * ratio))
        heights = [max(1, round(height * target_width / width)) for width, height in sizes]
        total_height = sum(heights)

    canvas = Image.new("RGB", (target_width, total_height), "white")
    y = 0
    try:
        for image_path, height in zip(image_paths, heights):
            try:
                with Image.open(image_path) as source:
                    source = ImageOps.exif_transpose(source).convert("RGBA")
                    resized = source.resize((target_width, height), Image.Resampling.LANCZOS)
                    background = Image.new("RGBA", resized.size, "white")
                    background.alpha_composite(resized)
                    canvas.paste(background.convert("RGB"), (0, y))
                    y += height
            except Exception as exc:
                raise RuntimeError(f"원본 이미지 병합 실패: {image_path} / {exc}") from exc

        temp_path = output_path.with_name(output_path.stem + ".tmp" + output_path.suffix)
        canvas.save(temp_path, "JPEG", quality=quality, optimize=True, subsampling=0)
        temp_path.replace(output_path)
    finally:
        canvas.close()

    return target_width, total_height


def merge_with_gif_boundaries(
    image_paths: list[Path], result_folder: Path, quality: int, overwrite: bool
) -> tuple[int, int, int]:
    """Merge still-image runs and keep each GIF unchanged between the runs."""
    if result_folder.exists() and not overwrite:
        return 0, 0, 0

    temp_folder = result_folder.with_name(result_folder.name + "_생성중")
    if temp_folder.exists():
        shutil.rmtree(temp_folder)
    temp_folder.mkdir(parents=True)

    output_index = 1
    merged_groups = 0
    gif_count = 0
    still_group: list[Path] = []

    def save_still_group() -> None:
        nonlocal output_index, merged_groups, still_group
        if not still_group:
            return
        destination = temp_folder / f"{output_index:03d}.jpg"
        merge_images(still_group, destination, quality)
        output_index += 1
        merged_groups += 1
        still_group = []

    try:
        for image_path in image_paths:
            if image_path.suffix.casefold() == ".gif":
                save_still_group()
                destination = temp_folder / f"{output_index:03d}.gif"
                shutil.copy2(image_path, destination)
                output_index += 1
                gif_count += 1
            else:
                still_group.append(image_path)
        save_still_group()

        if result_folder.exists():
            shutil.rmtree(result_folder)
        temp_folder.replace(result_folder)
    except Exception:
        if temp_folder.exists():
            shutil.rmtree(temp_folder)
        raise

    return output_index - 1, merged_groups, gif_count


def process_vendor(
    vendor_folder: Path,
    overwrite: bool,
    quality: int,
    selected_product_codes: set[str] | None = None,
) -> tuple[list[dict[str, object]], int, int, int]:
    if not vendor_folder.is_dir():
        raise FileNotFoundError(f"입점업체 폴더를 찾을 수 없습니다: {vendor_folder}")

    product_folders = sorted(
        (
            path
            for path in vendor_folder.iterdir()
            if path.is_dir()
            and (
                selected_product_codes is None
                or path.name.casefold() in selected_product_codes
            )
        ),
        key=natural_key,
    )
    if not product_folders:
        raise RuntimeError("조건에 맞는 상품코드 폴더가 없습니다.")

    print(f"입점업체: {vendor_folder.name}")
    print(f"하위 폴더: {len(product_folders)}개")
    print()

    results: list[dict[str, object]] = []
    completed = skipped = failed = 0

    for index, product_folder in enumerate(product_folders, start=1):
        detail_folder = product_folder / "상세"
        output_path = detail_folder / OUTPUT_NAME
        result_folder = detail_folder / "병합결과"
        prefix = f"[{index}/{len(product_folders)}] {product_folder.name}"

        try:
            if not detail_folder.is_dir():
                raise FileNotFoundError("상세 폴더 없음")
            image_paths = collect_images(detail_folder, output_path)
            if not image_paths:
                raise RuntimeError("합칠 이미지 없음")
            if len(image_paths) == 1:
                print(f"{prefix} - PASS (원본 이미지 1개)")
                status = "PASS"
                message = f"병합 불필요 / 원본 이미지 1개 / {image_paths[0]}"
                skipped += 1
            elif result_folder.exists() and not overwrite:
                print(f"{prefix} - 기존 결과 건너뜀")
                status = "건너뜀"
                message = str(result_folder)
                skipped += 1
            else:
                output_count, group_count, gif_count = merge_with_gif_boundaries(
                    image_paths, result_folder, quality, overwrite
                )
                print(
                    f"{prefix} - 완료 (결과 {output_count}개: "
                    f"합친 이미지 {group_count}개 + GIF {gif_count}개)"
                )
                status = "완료"
                message = (
                    f"결과 {output_count}개 / 정지 이미지 구간 {group_count}개 / "
                    f"GIF {gif_count}개 / {result_folder}"
                )
                completed += 1
        except Exception as exc:
            print(f"{prefix} - 실패: {exc}")
            status = "실패"
            message = str(exc)
            failed += 1

        results.append(
            {
                "순번": index,
                "입점업체": vendor_folder.name,
                "상품코드": product_folder.name,
                "상태": status,
                "내용": message,
            }
        )

    return results, completed, skipped, failed


def vendors_from_config(config_path: Path) -> list[Path]:
    with config_path.open("r", encoding="utf-8-sig") as file:
        config = json.load(file)
    suppliers = config.get("suppliers")
    if not isinstance(suppliers, list) or not suppliers:
        raise RuntimeError("이미지합치기_대상.json의 suppliers 목록이 비어 있습니다.")

    root_folder_value = str(config.get("root_folder", "")).strip()
    image_root = Path(root_folder_value) if root_folder_value else DEFAULT_ROOT

    vendor_folders = []
    for supplier in suppliers:
        supplier_name = str(supplier).strip()
        if supplier_name:
            vendor_folders.append(image_root / supplier_name)
    if not vendor_folders:
        raise RuntimeError("이미지합치기_대상.json에 유효한 입점업체명이 없습니다.")
    return vendor_folders


def product_codes_from_config(config_path: Path) -> set[str] | None:
    with config_path.open("r", encoding="utf-8-sig") as file:
        config = json.load(file)
    values = config.get("product_codes")
    if values is None:
        return None
    if not isinstance(values, list):
        raise RuntimeError("product_codes는 배열 형식이어야 합니다.")
    codes = {str(value).strip().casefold() for value in values if str(value).strip()}
    if not codes:
        raise RuntimeError("product_codes 목록이 비어 있습니다.")
    return codes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="입점업체 하위의 모든 상품코드/상세 이미지를 상품별로 세로 병합합니다."
    )
    parser.add_argument("vendor_folder", nargs="?", type=Path)
    parser.add_argument("--config", type=Path, help="이미지합치기 전용 JSON으로 업체 선택")
    parser.add_argument("--overwrite", action="store_true", help="기존 결과도 다시 생성")
    parser.add_argument("--quality", type=int, default=95)
    args = parser.parse_args()

    if not 1 <= args.quality <= 100:
        raise ValueError("quality는 1~100이어야 합니다.")

    if args.config:
        if not args.config.is_file():
            raise FileNotFoundError(f"설정 파일을 찾을 수 없습니다: {args.config}")
        vendor_folders = vendors_from_config(args.config)
        selected_product_codes = product_codes_from_config(args.config)
        print(f"이미지합치기 대상 입점업체: {len(vendor_folders)}개")
        if selected_product_codes is not None:
            print(f"지정 상품코드: {len(selected_product_codes)}개")
    elif args.vendor_folder:
        vendor_folders = [args.vendor_folder]
        selected_product_codes = None
    else:
        selected = choose_vendor_folder()
        if selected is None:
            print("폴더 선택이 취소되었습니다.")
            return 0
        vendor_folders = [selected]
        selected_product_codes = None

    all_results: list[dict[str, object]] = []
    completed = skipped = failed = 0
    for vendor_index, vendor_folder in enumerate(vendor_folders, start=1):
        print()
        print(f"===== 업체 {vendor_index}/{len(vendor_folders)} =====")
        try:
            results, vendor_completed, vendor_skipped, vendor_failed = process_vendor(
                vendor_folder, args.overwrite, args.quality, selected_product_codes
            )
            all_results.extend(results)
            completed += vendor_completed
            skipped += vendor_skipped
            failed += vendor_failed
        except Exception as exc:
            print(f"업체 처리 실패: {vendor_folder.name} - {exc}")
            all_results.append(
                {"순번": "", "입점업체": vendor_folder.name, "상품코드": "", "상태": "실패", "내용": str(exc)}
            )
            failed += 1

    log_folder = Path(__file__).resolve().parent / "logs"
    log_folder.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_folder / f"대상업체_이미지합치기_{timestamp}.csv"
    with log_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=["순번", "입점업체", "상품코드", "상태", "내용"]
        )
        writer.writeheader()
        writer.writerows(all_results)

    print()
    print(f"종료: 완료 {completed} / 건너뜀 {skipped} / 실패 {failed}")
    print(f"작업 기록: {log_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"실행 중단: {exc}", file=sys.stderr)
        raise SystemExit(1)
