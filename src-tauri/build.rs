use std::{fs, path::Path};

fn stage_image(source: &Path, output: &Path) {
    let bytes = fs::read(source).expect("read Studio artwork");
    if fs::read(output).ok().as_ref() != Some(&bytes) {
        fs::create_dir_all(output.parent().unwrap()).expect("create Studio asset directory");
        fs::write(output, bytes).expect("stage Studio artwork");
    }
}

fn main() {
    // Both desktop clients ship the same artwork. Only stage the bundled images.
    let output = Path::new("../ui/studio-art");
    for dir in ["", "Luna-Moonrise"] {
        let path = Path::new("../assets/themes").join(dir);
        println!("cargo:rerun-if-changed={}", path.display());
        for entry in fs::read_dir(path).unwrap() {
            let entry = entry.unwrap();
            if entry.path().extension().is_some_and(|ext| ext == "png" || (dir == "Luna-Moonrise" && ext == "svg")) {
                stage_image(&entry.path(), &output.join(dir).join(entry.file_name()));
            }
        }
    }
    println!("cargo:rerun-if-changed=../assets/luna-asset-sheet.png");
    stage_image(
        Path::new("../assets/luna-asset-sheet.png"),
        &output.join("sheet.png"),
    );
    for filename in ["macabre-crest.png", "crimson-macabre.png"] {
        let source = Path::new("../assets").join(filename);
        println!("cargo:rerun-if-changed={}", source.display());
        stage_image(&source, &output.join(filename));
    }
    tauri_build::build()
}
