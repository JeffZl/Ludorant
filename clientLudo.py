# Ludo Game Logic
# Based on/Adapted from: Ludo-CLI by SanshrayGit
# Source: https://github.com/SanshrayGit/Ludo-CLI
# Modified by JeffZl to support AsyncIO and Network Multiplayer (2025)
import asyncio
import sys
import os
import time

SERVER_IP = "172.25.128.70"
SERVER_PORT = 5000

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

async def receive_messages(reader):

    buffer = ""
    reading_board = False
    board_buffer = []
    latest_board = []
    
    reading_dice = False
    dice_buffer = []
    reading_standing = False
    standing_buffer = []

    try:
        while True:
            data = await reader.read(4096)
            if not data:
                print("\nDisconnected from server.")
                os._exit(0)
            
            decoded_data = data.decode('utf-8')
            buffer += decoded_data
            
            while '\n' in buffer:
                line, buffer = buffer.split('\n', 1)
                line = line.strip()
                if not line: continue
                
                if line == "BOARD_DATA":
                    reading_board = True
                    board_buffer = []
                elif line == "END_BOARD_DATA":
                    reading_board = False
                    latest_board = list(board_buffer)
                    clear_screen()
                    print("\n".join(latest_board))
                    print("\n> ", end="", flush=True)
                elif reading_board:
                    board_buffer.append(line)
                
                elif line == "DICE_RESULT":
                    reading_dice = True
                    dice_buffer = []
                elif line == "END_DICE_RESULT":
                    reading_dice = False
                    clear_screen()
                    if latest_board:
                        print("\n".join(latest_board))
                    print("\n" + "\n".join(dice_buffer))
                    print("> ", end="", flush=True)
                elif reading_dice:
                    dice_buffer.append(line)
                    
                elif line == "STANDING":
                    reading_standing = True
                    standing_buffer = []
                elif line == "END_STANDING":
                    reading_standing = False
                    print("\n" + "\n".join(standing_buffer))
                    print("> ", end="", flush=True)
                elif reading_standing:
                    standing_buffer.append(line)

                elif line.startswith("CHAT"):
                    print(f"\n[GAME] {line[5:]}")
                    print("> ", end="", flush=True)
                elif line == "YOUR_TURN":
                    print("\n*** IT IS YOUR TURN! ***")
                    print("Press ENTER to roll the dice.")
                    print("> ", end="", flush=True)
                elif line.startswith("ASK_PAWN"):
                    options = line[9:]
                    print(f"\nMultiple pawns can move: {options}")
                    print("Type the pawn number (e.g., 1) to MOVE.")
                    print("> ", end="", flush=True)
                elif line == "GAME_OVER":
                    print("\n*** GAME OVER ***")
                elif line.startswith("ERROR"):
                    print(f"\nError: {line[6:]}")
                    print("> ", end="", flush=True)
                elif line == "GAME_START":
                    print("\n*** GAME STARTED ***")
                else:
                    pass
                    
    except Exception as e:
        print(f"\nError receiving data: {e}")
        os._exit(1)

async def get_input():
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, sys.stdin.readline)

async def user_input_loop(writer):
    print("\nWaiting for game to start...")
    print("Type 'START' to start the game (needs min 2 players).")
    print("Press ENTER to ROLL when it's your turn.")
    print("Type the pawn number (1-4) to MOVE when asked.")
    print("> ", end="", flush=True)
    
    while True:
        try:
            line = await get_input()
            cmd = line.strip()
            
            if not cmd:
                writer.write(b"ROLL\n")
                await writer.drain()
                print("> ", end="", flush=True)
                continue
                
            if cmd.isdigit():
                writer.write(f"MOVE {cmd}\n".encode('utf-8'))
                await writer.drain()
                print("> ", end="", flush=True)
                continue
            
            if cmd.lower() == "quit":
                break
                
            writer.write(f"{cmd}\n".encode('utf-8'))
            await writer.drain()
            print("> ", end="", flush=True)
            
        except Exception as e:
            print(f"Error reading input: {e}")
            break

async def main():
    try:
        reader, writer = await asyncio.open_connection(SERVER_IP, SERVER_PORT)
    except Exception as e:
        print(f"Could not connect to server: {e}")
        return

    print("Connected to Ludo Server.")

    
    writer.write(b"GET_COLORS\n")
    await writer.drain()
    
    colors = []
    while True:
        data = await reader.read(1024)
        msg = data.decode('utf-8')
        if "COLOR_LIST" in msg:
            parts = msg.strip().split()
            if len(parts) > 1:
                colors = parts[1].split(',')
            break
    
    if not colors:
        print("No colors available (Game full?).")
        writer.close()
        await writer.wait_closed()
        return
        
    print("\nAvailable Colors:", ", ".join(colors))
    
    loop = asyncio.get_running_loop()
    while True:
        name = await loop.run_in_executor(None, input, "Enter your username: ")
        name = name.strip()
        if not name: continue
        
        color = await loop.run_in_executor(None, input, f"Choose color ({', '.join(colors)}): ")
        color = color.strip().lower()
        if color not in colors:
            print("Invalid color.")
            continue
            
        writer.write(f"JOIN {name} {color}\n".encode('utf-8'))
        await writer.drain()
        
        data = await reader.read(1024)
        response = data.decode('utf-8')
        if "JOIN_SUCCESS" in response:
            print("Successfully joined!")
            break
        else:
            print(f"Join failed: {response}")

    try:
        await asyncio.gather(
            receive_messages(reader),
            user_input_loop(writer)
        )
    except Exception as e:
        pass
    finally:
        writer.close()
        await writer.wait_closed()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

