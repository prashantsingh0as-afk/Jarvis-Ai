import os
from time import sleep
from random import randint
from PIL import Image
from dotenv import get_key
from huggingface_hub import InferenceClient


HF_TOKEN = get_key(".env", "HuggingFaceAPIKey")

client = InferenceClient(
    provider="fal-ai",
    api_key=HF_TOKEN,
)


def open_images(prompt):
    folder_path = r"Data"
    prompt = prompt.replace(" ", "_")

    files = [f"{prompt}{i}.jpg" for i in range(1, 5)]

    for jpg_file in files:
        image_path = os.path.join(folder_path, jpg_file)

        try:
            img = Image.open(image_path)
            print(f"Opening image: {image_path}")
            img.show()
            sleep(1)
        except IOError:
            print(f"Unable to open {image_path}")


def generate_images(prompt: str):
    os.makedirs("Data", exist_ok=True)
    saved_any = False

    for i in range(4):
        try:
            image = client.text_to_image(
                prompt,
                model="black-forest-labs/FLUX.1-Krea-dev",
            )

            file_path = fr"Data\{prompt.replace(' ', '_')}{i + 1}.jpg"
            image.save(file_path)
            print(f"Saved: {file_path}")
            saved_any = True

        except Exception as e:
            print(f"Failed to generate image {i + 1}: {e}")

    return saved_any


def GenerateImages(prompt: str):
    success = generate_images(prompt)
    if success:
        open_images(prompt)
    else:
        print("No images were generated.")


if __name__ == "__main__":
    print("Waiting for image request...")

    while True:
        try:
            with open(r"Frontend\Files\ImageGeneration.data", "r", encoding="utf-8") as f:
                data = f.read().strip()

            parts = data.split(",")

            if len(parts) == 2:
                prompt = parts[0].strip()
                status = parts[1].strip()

                if status == "True":
                    print(f"Generating Images for: {prompt} ...")
                    GenerateImages(prompt=prompt)

                    with open(r"Frontend\Files\ImageGeneration.data", "w", encoding="utf-8") as f:
                        f.write("False,False")

                    print("Done!")
                    print("Waiting for image request...")

            sleep(1)

        except KeyboardInterrupt:
            print("\nProgram stopped by user.")
            break

        except Exception as e:
            print(f"Loop Error: {e}")
            sleep(1)