# Ludo Game Logic
# Based on/Adapted from: Ludo-CLI by SanshrayGit
# Source: https://github.com/SanshrayGit/Ludo-CLI
# Modified by JeffZl to support AsyncIO and Network Multiplayer (2025)
import asyncio
import sys
import os
import time

sys.path.append(os.getcwd())

from ludo.game import Game, Player
from ludo.game import Die
from ludo.painter import present_6_die_name

HOST = '172.25.128.70'
PORT = 5000

clients = {}

game = Game()
game_started = False

waiting_for_move = False
current_turn_writer = None

print(f"Ludo Server running on {HOST}:{PORT}...")

async def broadcast(message, exclude_writer=None):
    for writer in clients:
        if writer != exclude_writer:
            try:
                writer.write(f"{message}\n".encode('utf-8'))
                await writer.drain()
            except:
                pass

async def send_to(writer, message):
    try:
        writer.write(f"{message}\n".encode('utf-8'))
        await writer.drain()
    except:
        pass

def get_available_colors():
    all_colors = ['yellow', 'blue', 'red', 'green']
    taken_colors = [c['color'] for c in clients.values() if c['color']]
    return [color for color in all_colors if color not in taken_colors]

async def broadcast_dice(number, name):
    visual = present_6_die_name(number, name)
    await broadcast(f"DICE_RESULT\n{visual}\nEND_DICE_RESULT")

async def broadcast_standing():
    if not game.standing: return
    standing_list = ["{} - {}".format(index + 1, player)
                     for index, player in enumerate(game.standing)]
    msg = "Standing:\n" + "\n".join(standing_list)
    await broadcast(f"STANDING\n{msg}\nEND_STANDING")

async def broadcast_board():
    board_str = game.get_board_pic()
    await broadcast(f"BOARD_DATA\n{board_str}\nEND_BOARD_DATA")

async def next_turn_logic():
    global current_turn_writer, waiting_for_move
    
    next_player = game._get_next_turn()
    game.curr_player = next_player
    
    found = False
    for writer, data in clients.items():
        if data['player_obj'] == next_player:
            current_turn_writer = writer
            found = True
            break
            
    if found:
        await send_to(current_turn_writer, "YOUR_TURN")
        await broadcast(f"CHAT It is {clients[current_turn_writer]['name']}'s turn.", exclude_writer=current_turn_writer)
        waiting_for_move = False
    else:
        print("Error: Could not find socket for next player")

async def handle_command(writer, command, args):
    global game_started, waiting_for_move, current_turn_writer
    
    client_data = clients[writer]
    
    if command == "GET_COLORS":
        colors = get_available_colors()
        await send_to(writer, f"COLOR_LIST {','.join(colors)}")
        
    elif command == "JOIN":
        if game_started:
            await send_to(writer, "ERROR Game already started")
            return

        if len(args) < 2:
            await send_to(writer, "ERROR Usage: JOIN <name> <color>")
            return
            
        name = args[0]
        color = args[1].lower()
        
        available = get_available_colors()
        if color not in available:
            await send_to(writer, f"ERROR Color {color} not available. Available: {','.join(available)}")
            return
            
        player = Player(color, name)
        game.add_palyer(player)
        
        client_data['name'] = name
        client_data['color'] = color
        client_data['player_obj'] = player
        
        await send_to(writer, "JOIN_SUCCESS")
        await broadcast(f"CHAT {name} joined as {color}")
        
    elif command == "START":
        if len(clients) < 2:
            await send_to(writer, "ERROR Need at least 2 players to start")
            return
        if game_started:
            await send_to(writer, "ERROR Game already started")
            return
            
        game_started = True
        await broadcast("GAME_START")
        await broadcast_board()
        
        await next_turn_logic()

    elif command == "ROLL":
        if not game_started:
            await send_to(writer, "ERROR Game not started")
            return
            
        if writer != current_turn_writer:
            await send_to(writer, "ERROR It is not your turn")
            return
            
        if waiting_for_move:
            await send_to(writer, "ERROR You already rolled. Please move.")
            return
            
        rolled_val = Die.throw()
        game.rolled_value = rolled_val
        await broadcast_dice(rolled_val, client_data['name'])
        await asyncio.sleep(0.5)
        
        allowed_pawns = game.get_allowed_pawns_to_move(client_data['player_obj'], rolled_val)
        game.allowed_pawns = allowed_pawns
        
        if not allowed_pawns:
            await broadcast(f"CHAT {client_data['name']} cannot move.")
            game.index = -1
            game.picked_pawn = None
            await next_turn_logic()
            
        elif len(allowed_pawns) == 1:
            pawn = allowed_pawns[0]
            game.index = 0
            game.picked_pawn = pawn
            game._make_move(client_data['player_obj'], pawn)
            await broadcast(f"CHAT {client_data['name']} moved pawn {pawn.id}")
            await broadcast_board()
            
            if game.finished:
                await broadcast("GAME_OVER")
                await broadcast_standing()
            else:
                await next_turn_logic()
                
        else:
            waiting_for_move = True
            options = [f"{i+1}:{p.id}" for i, p in enumerate(allowed_pawns)]
            await send_to(writer, f"ASK_PAWN {' '.join(options)}")
            await broadcast(f"CHAT {client_data['name']} is choosing a pawn...")

    elif command == "MOVE":
        if not game_started: return
        if writer != current_turn_writer: return
        if not waiting_for_move:
            await send_to(writer, "ERROR You need to roll first")
            return
            
        try:
            index = int(args[0]) - 1
            if index < 0 or index >= len(game.allowed_pawns):
                await send_to(writer, "ERROR Invalid pawn selection")
                return
                
            pawn = game.allowed_pawns[index]
            game.index = index
            game.picked_pawn = pawn
            game._make_move(client_data['player_obj'], pawn)
            
            await broadcast(f"CHAT {client_data['name']} moved pawn {pawn.id}")
            await broadcast_board()
            
            if game.finished:
                await broadcast("GAME_OVER")
                await broadcast_standing()
            else:
                await next_turn_logic()
                
        except ValueError:
            await send_to(writer, "ERROR Invalid input")

async def handle_client(reader, writer):
    addr = writer.get_extra_info('peername')
    print(f"New connection from {addr}")
    
    clients[writer] = {'name': None, 'color': None, 'player_obj': None}
    
    try:
        while True:
            data = await reader.read(1024)
            if not data:
                break
            
            message = data.decode('utf-8')
            lines = message.strip().split('\n')
            for line in lines:
                parts = line.split()
                if not parts: continue
                cmd = parts[0]
                args = parts[1:]
                await handle_command(writer, cmd, args)
                
    except Exception as e:
        print(f"Error with {addr}: {e}")
    finally:
        print(f"Closed connection from {addr}")
        if writer in clients:
            del clients[writer]
        writer.close()
        await writer.wait_closed()

async def main():
    server = await asyncio.start_server(handle_client, HOST, PORT)
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass


